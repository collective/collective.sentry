from collective.sentry.tests.utils import captured_transactions
from collective.sentry.tests.utils import CapturingTransport
from collective.sentry.tests.utils import FakeRequest
from collective.sentry.tests.utils import FakeResponse
from collective.sentry.tests.utils import reset_sentry
from zope.component import getGlobalSiteManager
from ZPublisher import WSGIPublisher
from ZPublisher.interfaces import IPubFailure

import contextlib
import sentry_sdk
import unittest


class TestSetupOnce(unittest.TestCase):
    def setUp(self):
        reset_sentry()
        self._orig_pubevents = WSGIPublisher.transaction_pubevents
        self.calls = []
        self.swallow = False

        @contextlib.contextmanager
        def stub_pubevents(request, response, tm=None):
            self.calls.append(sentry_sdk.get_isolation_scope())
            try:
                yield
            except ValueError:
                if not self.swallow:
                    raise

        WSGIPublisher.transaction_pubevents = stub_pubevents

    def tearDown(self):
        WSGIPublisher.transaction_pubevents = self._orig_pubevents
        from collective.sentry.capture import on_pub_failure

        getGlobalSiteManager().unregisterHandler(on_pub_failure, (IPubFailure,))
        reset_sentry()

    def _init(self):
        from collective.sentry.integration import ZopeIntegration

        sentry_sdk.init(
            dsn="https://x@example.com/1",
            transport=CapturingTransport(),
            default_integrations=False,
            integrations=[ZopeIntegration()],
        )

    def _request(self, path="/plone/some-view"):
        return FakeRequest(environ={"PATH_INFO": path, "REQUEST_METHOD": "GET"})

    def test_wraps_transaction_pubevents_once(self):
        self._init()
        wrapped = WSGIPublisher.transaction_pubevents
        self.assertTrue(getattr(wrapped, "_sentry_wrapped", False))
        reset_sentry()  # allows setup_once to run again
        self._init()
        self.assertIs(WSGIPublisher.transaction_pubevents, wrapped)

    def test_registers_pub_failure_handler(self):
        from collective.sentry.capture import on_pub_failure

        self._init()
        handlers = list(getGlobalSiteManager().registeredHandlers())
        self.assertIn(on_pub_failure, [h.handler for h in handlers])

    def test_request_gets_isolated_scope_and_transaction(self):
        self._init()
        outer = sentry_sdk.get_isolation_scope()
        with WSGIPublisher.transaction_pubevents(self._request(), None):
            inside = sentry_sdk.get_isolation_scope()
        inner = self.calls[0]
        self.assertIsNot(inner, outer)
        self.assertIs(inside, inner)
        self.assertEqual(inner._transaction, "/plone/some-view")
        self.assertIs(sentry_sdk.get_isolation_scope(), outer)

    def test_each_attempt_gets_its_own_scope(self):
        self._init()
        for path in ("/first", "/second"):
            with WSGIPublisher.transaction_pubevents(self._request(path), None):
                pass
        first, second = self.calls
        self.assertIsNot(first, second)
        self.assertEqual(first._transaction, "/first")
        self.assertEqual(second._transaction, "/second")

    def test_reraised_exception_propagates(self):
        self._init()
        outer = sentry_sdk.get_isolation_scope()
        with self.assertRaises(ValueError):
            with WSGIPublisher.transaction_pubevents(self._request(), None):
                raise ValueError("boom")
        self.assertIs(sentry_sdk.get_isolation_scope(), outer)

    def _transactions(self, request, response, exception=None):
        """Publish once with tracing on; the transactions sent."""
        self._init()
        client = sentry_sdk.get_client()
        client.options["traces_sample_rate"] = 1.0
        try:
            with WSGIPublisher.transaction_pubevents(request, response):
                if exception is not None:
                    raise exception
        finally:
            client.flush()
        return captured_transactions(client.transport)

    def test_traces_sampler_gets_wsgi_environ(self):
        contexts = []

        def sampler(context):
            contexts.append(context)
            return 1.0

        self._init()
        sentry_sdk.get_client().options["traces_sampler"] = sampler
        request = self._request()
        with WSGIPublisher.transaction_pubevents(request, FakeResponse(200)):
            pass
        self.assertIs(contexts[0]["wsgi_environ"], request.environ)

    def test_transaction_has_response_status(self):
        (transaction_,) = self._transactions(self._request(), FakeResponse(302))
        self.assertEqual(transaction_["status"], 302)
        self.assertEqual(transaction_["name"], "/plone/some-view")

    def test_transaction_named_after_actual_url(self):
        request = FakeRequest(
            environ={"PATH_INFO": "/VirtualHostBase/http/x:80/plone/VirtualHostRoot/a"},
            other={"ACTUAL_URL": "http://x/a"},
        )
        (transaction_,) = self._transactions(request, FakeResponse(200))
        self.assertEqual(transaction_["name"], "/a")

    def test_unhandled_exception_is_status_500(self):
        with self.assertRaises(ValueError):
            self._transactions(self._request(), FakeResponse(200), ValueError("x"))
        (transaction_,) = captured_transactions(sentry_sdk.get_client().transport)
        self.assertEqual(transaction_["status"], 500)

    def test_handled_exception_has_response_status(self):
        self.swallow = True
        (transaction_,) = self._transactions(
            self._request(), FakeResponse(503), ValueError("handled")
        )
        self.assertEqual(transaction_["status"], 503)

    def test_handled_exception_stays_swallowed(self):
        # transaction_pubevents does not re-raise when an exception view
        # rendered the response; the wrapper must not change that.
        self.swallow = True
        self._init()
        outer = sentry_sdk.get_isolation_scope()
        with WSGIPublisher.transaction_pubevents(self._request(), None):
            raise ValueError("handled")
        self.assertIs(sentry_sdk.get_isolation_scope(), outer)
