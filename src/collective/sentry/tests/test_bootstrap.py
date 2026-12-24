from collective.sentry.scrubbing import scrub_log
from collective.sentry.tests.utils import captured_events
from collective.sentry.tests.utils import CapturingTransport
from collective.sentry.tests.utils import reset_sentry
from unittest import mock
from zope.component import getGlobalSiteManager
from ZPublisher import WSGIPublisher
from ZPublisher.interfaces import IPubFailure

import logging
import sentry_sdk
import unittest
import warnings

DSN = "https://x@example.com/1"


class TestLoggingIntegration(unittest.TestCase):
    def _call_with(self, integration_class):
        from collective.sentry.bootstrap import _logging_integration

        with mock.patch(
            "collective.sentry.bootstrap.LoggingIntegration", integration_class
        ):
            return _logging_integration()

    def test_sdk_2_uses_level_for_breadcrumbs(self):
        class LoggingIntegration2:
            def __init__(self, level=None, event_level=None, sentry_logs_level=None):
                self.kwargs = dict(level=level, event_level=event_level)

        integration = self._call_with(LoggingIntegration2)
        self.assertEqual(
            integration.kwargs, dict(level=logging.INFO, event_level=logging.ERROR)
        )

    def test_sdk_3_uses_breadcrumb_level(self):
        class LoggingIntegration3:
            def __init__(self, level=None, event_level=None, breadcrumb_level=None):
                self.kwargs = dict(
                    level=level,
                    event_level=event_level,
                    breadcrumb_level=breadcrumb_level,
                )

        integration = self._call_with(LoggingIntegration3)
        self.assertEqual(
            integration.kwargs,
            dict(breadcrumb_level=logging.INFO, level=None, event_level=logging.ERROR),
        )

    def test_sdk_2_logs_level(self):
        from collective.sentry.bootstrap import _logging_integration

        class LoggingIntegration2:
            def __init__(self, level=None, event_level=None, sentry_logs_level=None):
                self.sentry_logs_level = sentry_logs_level

        with mock.patch(
            "collective.sentry.bootstrap.LoggingIntegration", LoggingIntegration2
        ):
            integration = _logging_integration(logging.WARNING)
        self.assertEqual(integration.sentry_logs_level, logging.WARNING)

    def test_sdk_3_logs_level(self):
        from collective.sentry.bootstrap import _logging_integration

        class LoggingIntegration3:
            def __init__(self, level=None, event_level=None, breadcrumb_level=None):
                self.level = level

        with mock.patch(
            "collective.sentry.bootstrap.LoggingIntegration", LoggingIntegration3
        ):
            integration = _logging_integration(logging.WARNING)
        self.assertEqual(integration.level, logging.WARNING)


class TestLogsOptions(unittest.TestCase):
    def _call_with(self, integration_class, client_constructor):
        from collective.sentry.bootstrap import _logs_options

        with (
            mock.patch(
                "collective.sentry.bootstrap.LoggingIntegration", integration_class
            ),
            mock.patch(
                "collective.sentry.bootstrap.ClientConstructor", client_constructor
            ),
        ):
            return _logs_options()

    class LoggingIntegration2:
        def __init__(self, level=None, event_level=None, sentry_logs_level=None):
            pass

    def test_sdk_2_enable_logs(self):
        class ClientConstructor:
            def __init__(self, dsn=None, enable_logs=False, _experiments=None):
                pass

        self.assertEqual(
            self._call_with(self.LoggingIntegration2, ClientConstructor),
            {"enable_logs": True, "before_send_log": scrub_log},
        )

    def test_sdk_2_before_2_48_experiments(self):
        class ClientConstructor:
            def __init__(self, dsn=None, _experiments=None):
                pass

        self.assertEqual(
            self._call_with(self.LoggingIntegration2, ClientConstructor),
            {"_experiments": {"enable_logs": True, "before_send_log": scrub_log}},
        )

    def test_sdk_3_only_needs_the_filter(self):
        class LoggingIntegration3:
            def __init__(self, level=None, event_level=None, breadcrumb_level=None):
                pass

        class ClientConstructor:
            def __init__(self, dsn=None, _experiments=None):
                pass

        self.assertEqual(
            self._call_with(LoggingIntegration3, ClientConstructor),
            {"before_send_log": scrub_log},
        )


class TestLogsLevel(unittest.TestCase):
    def _call(self, **env):
        from collective.sentry.bootstrap import _logs_level

        return _logs_level(env)

    def test_off_by_default(self):
        self.assertIsNone(self._call())
        self.assertIsNone(self._call(SENTRY_LOGS_LEVEL="DEBUG"))

    def test_off(self):
        for value in ("0", "false", "No", "off", ""):
            self.assertIsNone(self._call(SENTRY_ENABLE_LOGS=value), value)

    def test_on_defaults_to_info(self):
        for value in ("1", "true", "Yes", "ON"):
            self.assertEqual(self._call(SENTRY_ENABLE_LOGS=value), logging.INFO)

    def test_level_name_or_number(self):
        self.assertEqual(
            self._call(SENTRY_ENABLE_LOGS="1", SENTRY_LOGS_LEVEL="warning"),
            logging.WARNING,
        )
        self.assertEqual(self._call(SENTRY_ENABLE_LOGS="1", SENTRY_LOGS_LEVEL="25"), 25)

    def test_malformed_enable_raises_clear_error(self):
        with self.assertRaises(RuntimeError) as ctx:
            self._call(SENTRY_ENABLE_LOGS="enabled")
        self.assertIn("SENTRY_ENABLE_LOGS", str(ctx.exception))

    def test_malformed_level_raises_clear_error(self):
        with self.assertRaises(RuntimeError) as ctx:
            self._call(SENTRY_ENABLE_LOGS="1", SENTRY_LOGS_LEVEL="LOUD")
        self.assertIn("SENTRY_LOGS_LEVEL", str(ctx.exception))


class TestBootstrap(unittest.TestCase):
    def setUp(self):
        reset_sentry()
        self._orig_pubevents = WSGIPublisher.transaction_pubevents

    def tearDown(self):
        # initialize_from_environ() runs ZopeIntegration.setup_once(), which
        # wraps WSGIPublisher.transaction_pubevents and registers on_pub_failure as
        # an IPubFailure handler. Undo both, or a later test/layer that
        # checks the "_sentry_wrapped" guard thinks setup already happened
        # and skips it -- while the handler registration itself doesn't
        # survive a zope.testing.cleanup.cleanUp() (e.g. at the start of the
        # functional test layer), leaving no handler registered at all.
        WSGIPublisher.transaction_pubevents = self._orig_pubevents
        from collective.sentry.capture import on_pub_failure

        getGlobalSiteManager().unregisterHandler(on_pub_failure, (IPubFailure,))
        reset_sentry()

    def _call(self, **env):
        from collective.sentry.bootstrap import initialize_from_environ

        return initialize_from_environ(env)

    def test_disable_wins(self):
        self.assertFalse(self._call(SENTRY_DISABLE="1", SENTRY_DSN=DSN))

    def test_missing_dsn_skips_without_error(self):
        self.assertFalse(self._call())

    def test_optional_is_deprecated(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            self._call(SENTRY_OPTIONAL="1")
        self.assertTrue(any(w.category is DeprecationWarning for w in caught))

    def test_deployer_init_wins(self):
        sentry_sdk.init(
            dsn=DSN, transport=CapturingTransport(), default_integrations=False
        )
        self.assertFalse(self._call(SENTRY_DSN=DSN))

    def test_initializes_with_zope_integration(self):
        from collective.sentry.integration import ZopeIntegration

        self.assertTrue(self._call(SENTRY_DSN=DSN, SENTRY_ENVIRONMENT="testing"))
        client = sentry_sdk.get_client()
        self.assertTrue(client.is_active())
        self.assertEqual(client.options["environment"], "testing")
        self.assertIsNotNone(client.get_integration(ZopeIntegration))

    def test_initializes_with_error_log_capture(self):
        from sentry_sdk.integrations.logging import LoggingIntegration

        self._call(SENTRY_DSN=DSN)
        integration = sentry_sdk.get_client().get_integration(LoggingIntegration)
        self.assertIsNotNone(integration)

    def test_max_length_only_when_set(self):
        self._call(SENTRY_DSN=DSN)
        default_len = sentry_sdk.get_client().options["max_value_length"]
        reset_sentry()
        self._call(SENTRY_DSN=DSN, SENTRY_MAX_LENGTH="512")
        self.assertEqual(sentry_sdk.get_client().options["max_value_length"], 512)
        self.assertNotEqual(default_len, 512)

    def test_malformed_max_length_raises_clear_error(self):
        with self.assertRaises(RuntimeError) as ctx:
            self._call(SENTRY_DSN=DSN, SENTRY_MAX_LENGTH="abc")
        self.assertIn("SENTRY_MAX_LENGTH", str(ctx.exception))

    def test_malformed_report_bad_request_raises_clear_error(self):
        with self.assertRaises(RuntimeError) as ctx:
            self._call(SENTRY_DSN=DSN, SENTRY_REPORT_BAD_REQUEST="all")
        self.assertIn("SENTRY_REPORT_BAD_REQUEST", str(ctx.exception))

    def test_extra_integrations_loaded(self):
        self.assertTrue(
            self._call(
                SENTRY_DSN=DSN,
                SENTRY_INTEGRATIONS="sentry_sdk.integrations.argv.ArgvIntegration",
            )
        )
        from sentry_sdk.integrations.argv import ArgvIntegration

        self.assertIsNotNone(sentry_sdk.get_client().get_integration(ArgvIntegration))

    def test_bogus_integration_name_raises_clear_error(self):
        with self.assertRaises(RuntimeError) as ctx:
            self._call(SENTRY_DSN=DSN, SENTRY_INTEGRATIONS="no.such.Thing")
        self.assertIn("SENTRY_INTEGRATIONS", str(ctx.exception))

    def test_dotless_integration_name_raises_clear_error(self):
        with self.assertRaises(RuntimeError) as ctx:
            self._call(SENTRY_DSN=DSN, SENTRY_INTEGRATIONS="BadName")
        self.assertIn("SENTRY_INTEGRATIONS", str(ctx.exception))

    def _bootstrap_with_transport(self, **env):
        transport = CapturingTransport()
        init = sentry_sdk.init

        def init_with_transport(*args, **kwargs):
            return init(*args, transport=transport, **kwargs)

        with mock.patch.object(sentry_sdk, "init", init_with_transport):
            self.assertTrue(self._call(SENTRY_DSN=DSN, **env))
        return transport

    def test_stack_of_logged_error_is_filtered(self):
        # The SDK adds this stack after the event processors have run.
        transport = self._bootstrap_with_transport()
        form = {"password": "geheim-123", "title": "ordinary"}  # noqa: F841
        logging.getLogger("collective.sentry.tests.logs").error("failed")
        (event,) = captured_events(transport)
        (thread,) = event["threads"]["values"]
        (frame,) = (
            frame
            for frame in thread["stacktrace"]["frames"]
            if frame["function"] == self._testMethodName
        )
        self.assertEqual(
            frame["vars"]["form"], {"password": "[Filtered]", "title": "'ordinary'"}
        )

    def _sent_logs(self, **env):
        """Bootstrap with env, log one record per level; the log bodies sent."""
        transport = self._bootstrap_with_transport(**env)
        logger = logging.getLogger("collective.sentry.tests.logs")
        logger.setLevel(logging.DEBUG)
        logger.info("info message")
        logger.warning("warning message")
        logger.warning("token=secret")
        # The access log is never sent.
        logging.getLogger("wsgi").warning("127.0.0.1 GET /?token=secret")
        sentry_sdk.get_client().flush()
        bodies = []
        for envelope in transport.envelopes:
            for item in envelope.items:
                if item.type == "log":
                    bodies.extend(log["body"] for log in item.payload.json["items"])
        return bodies

    def test_logs_off_by_default(self):
        self.assertEqual(self._sent_logs(), [])

    def test_logs_sent_when_enabled(self):
        self.assertEqual(
            self._sent_logs(SENTRY_ENABLE_LOGS="1"),
            ["info message", "warning message", "token=[Filtered]"],
        )

    def test_logs_level(self):
        self.assertEqual(
            self._sent_logs(SENTRY_ENABLE_LOGS="1", SENTRY_LOGS_LEVEL="WARNING"),
            ["warning message", "token=[Filtered]"],
        )

    def test_project_tag_set(self):
        self._call(SENTRY_DSN=DSN, SENTRY_PROJECT="portal")
        # global scope tags land on every event
        self.assertEqual(sentry_sdk.get_global_scope()._tags.get("project"), "portal")

    def test_traces_sample_rate_only_when_set(self):
        self._call(SENTRY_DSN=DSN)
        self.assertIsNone(sentry_sdk.get_client().options["traces_sample_rate"])
        reset_sentry()
        self._call(SENTRY_DSN=DSN, SENTRY_TRACES_SAMPLE_RATE="0.25")
        self.assertEqual(sentry_sdk.get_client().options["traces_sample_rate"], 0.25)

    def test_malformed_traces_sample_rate_raises_clear_error(self):
        for value in ("abc", "1.5", "-0.1", "nan"):
            with self.assertRaises(RuntimeError) as ctx:
                self._call(SENTRY_DSN=DSN, SENTRY_TRACES_SAMPLE_RATE=value)
            self.assertIn("SENTRY_TRACES_SAMPLE_RATE", str(ctx.exception))

    def test_profiling_only_when_set(self):
        self._call(SENTRY_DSN=DSN, SENTRY_TRACES_SAMPLE_RATE="1")
        self.assertIsNone(
            sentry_sdk.get_client().options["profile_session_sample_rate"]
        )
        reset_sentry()
        self._call(
            SENTRY_DSN=DSN,
            SENTRY_TRACES_SAMPLE_RATE="1",
            SENTRY_PROFILE_SESSION_SAMPLE_RATE="0.5",
        )
        options = sentry_sdk.get_client().options
        self.assertEqual(options["profile_session_sample_rate"], 0.5)
        self.assertEqual(options["profile_lifecycle"], "trace")

    def test_profiling_without_tracing_warns(self):
        with self.assertLogs("collective.sentry.bootstrap", "WARNING") as logs:
            self._call(SENTRY_DSN=DSN, SENTRY_PROFILE_SESSION_SAMPLE_RATE="1")
        self.assertIn("SENTRY_TRACES_SAMPLE_RATE", logs.output[0])

    def test_malformed_profile_session_sample_rate_raises_clear_error(self):
        with self.assertRaises(RuntimeError) as ctx:
            self._call(SENTRY_DSN=DSN, SENTRY_PROFILE_SESSION_SAMPLE_RATE="2")
        self.assertIn("SENTRY_PROFILE_SESSION_SAMPLE_RATE", str(ctx.exception))
