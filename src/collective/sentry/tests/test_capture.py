from collective.sentry.tests.utils import captured_events
from collective.sentry.tests.utils import CapturingTransport
from collective.sentry.tests.utils import FakeRequest
from collective.sentry.tests.utils import reset_sentry
from unittest import mock

import sentry_sdk
import unittest


class FakeErrorLog:
    _ignored_exceptions = ("NotFound", "Unauthorized")


class FakeContext:
    error_log = FakeErrorLog()


def _request(with_error_log=True):
    req = FakeRequest()
    req.PARENTS = [FakeContext()] if with_error_log else []
    return req


class FakePubFailure:
    def __init__(self, exc, request, retry=False):
        try:
            raise exc
        except Exception:
            import sys

            self.exc_info = sys.exc_info()
        self.request = request
        self.retry = retry


class TestShouldIgnore(unittest.TestCase):
    def test_ignored_name_matches(self):
        from collective.sentry.capture import should_ignore

        class NotFound(Exception):
            pass

        self.assertTrue(should_ignore(NotFound, _request()))

    def test_unlisted_exception_not_ignored(self):
        from collective.sentry.capture import should_ignore

        self.assertFalse(should_ignore(RuntimeError, _request()))

    def test_no_error_log_found(self):
        from collective.sentry.capture import should_ignore

        self.assertFalse(should_ignore(RuntimeError, _request(False)))
        self.assertFalse(should_ignore(RuntimeError, object()))

    def test_broken_error_log_does_not_hide_the_error(self):
        from collective.sentry.capture import should_ignore

        class DatabaseGone:
            @property
            def error_log(self):
                raise OSError("no connection to the database")

        with mock.patch(
            "collective.sentry.capture.getSite", return_value=DatabaseGone()
        ):
            self.assertFalse(should_ignore(RuntimeError, _request()))

    def test_none_exc_type(self):
        from collective.sentry.capture import should_ignore

        self.assertFalse(should_ignore(None, _request()))


class SiteErrorLog:
    _ignored_exceptions = ("Intercepted",)


class FakeSite:
    error_log = SiteErrorLog()


class TestShouldIgnoreWithSite(unittest.TestCase):
    """A site's error_log is used even when PARENTS[0] cannot acquire one."""

    def _should_ignore(self, exc_type, request, site):
        from collective.sentry.capture import should_ignore

        with mock.patch("collective.sentry.capture.getSite", return_value=site):
            return should_ignore(exc_type, request)

    def test_site_error_log_used_without_parents(self):
        class Intercepted(Exception):
            pass

        self.assertTrue(self._should_ignore(Intercepted, _request(False), FakeSite()))

    def test_site_error_log_wins_over_parents(self):
        class Intercepted(Exception):
            pass

        class NotFound(Exception):
            pass

        self.assertTrue(self._should_ignore(Intercepted, _request(), FakeSite()))
        self.assertFalse(self._should_ignore(NotFound, _request(), FakeSite()))

    def test_site_without_error_log_falls_back_to_parents(self):
        class NotFound(Exception):
            pass

        self.assertTrue(self._should_ignore(NotFound, _request(), object()))


class TestOnPubFailure(unittest.TestCase):
    def setUp(self):
        reset_sentry()
        self.transport = CapturingTransport()
        sentry_sdk.init(
            dsn="https://x@example.com/1",
            transport=self.transport,
            default_integrations=False,
        )

    def tearDown(self):
        reset_sentry()

    def test_captures_exception(self):
        from collective.sentry.capture import on_pub_failure

        on_pub_failure(FakePubFailure(RuntimeError("boom"), _request()))
        sentry_sdk.get_client().flush()
        events = captured_events(self.transport)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["exception"]["values"][0]["value"], "boom")

    def test_skips_retry(self):
        from collective.sentry.capture import on_pub_failure

        on_pub_failure(FakePubFailure(RuntimeError("boom"), _request(), retry=True))
        sentry_sdk.get_client().flush()
        self.assertEqual(captured_events(self.transport), [])

    def test_skips_ignored(self):
        from collective.sentry.capture import on_pub_failure

        class NotFound(Exception):
            pass

        on_pub_failure(FakePubFailure(NotFound("gone"), _request()))
        sentry_sdk.get_client().flush()
        self.assertEqual(captured_events(self.transport), [])


class BadRequest(Exception):
    """Not zExceptions.BadRequest: only that one, and subclasses, count."""


def _site_request(referer=None, published=True):
    """A request that traversed into the site at http://example.org."""
    environ = {} if referer is None else {"HTTP_REFERER": referer}
    other = {"SERVER_URL": "http://example.org"}
    if published:
        other["PUBLISHED"] = object()
    req = FakeRequest(environ=environ, other=other)
    req.PARENTS = [FakeContext(), FakeContext()]
    return req


def _root_request(referer=None):
    """A request that failed before traversal: PARENTS is the application."""
    environ = {} if referer is None else {"HTTP_REFERER": referer}
    req = FakeRequest(environ=environ, other={"SERVER_URL": "http://example.org"})
    req.PARENTS = [FakeContext()]
    return req


class TestIsUnreportedBadRequest(unittest.TestCase):
    def _check(self, request, exc_type=None, **environ):
        from collective.sentry.capture import is_unreported_bad_request
        from zExceptions import BadRequest

        return is_unreported_bad_request(exc_type or BadRequest, request, environ)

    def test_before_traversal(self):
        self.assertTrue(self._check(_root_request()))
        # Also with a Referer of the site: Zope could not read the request.
        self.assertTrue(self._check(_root_request("http://example.org/form")))

    def test_failed_traversal_is_not_before_traversal(self):
        self.assertTrue(self._check(_site_request(published=False)))
        self.assertFalse(
            self._check(_site_request("http://example.org/", published=False))
        )

    def test_without_referer(self):
        self.assertTrue(self._check(_site_request()))
        self.assertTrue(self._check(_site_request("")))

    def test_referer_of_another_site(self):
        self.assertTrue(self._check(_site_request("https://scanner.example.com/")))
        self.assertTrue(self._check(_site_request("not a url")))
        self.assertTrue(self._check(_site_request("http://[broken/")))

    def test_referer_of_the_site_is_reported(self):
        self.assertFalse(self._check(_site_request("http://example.org/news")))
        # Scheme, port and case of the host don't matter.
        self.assertFalse(self._check(_site_request("https://Example.ORG:8443/news")))

    def test_referer_of_a_frontend_host_is_reported(self):
        request = _site_request("https://www.example.org/news")
        self.assertTrue(self._check(request))
        self.assertFalse(
            self._check(
                request, SENTRY_FRONTEND_HOSTS="cms.example.org, WWW.example.org"
            )
        )

    def test_report_all(self):
        self.assertFalse(self._check(_root_request(), SENTRY_REPORT_BAD_REQUEST="1"))
        self.assertFalse(self._check(_site_request(), SENTRY_REPORT_BAD_REQUEST="on"))
        self.assertTrue(self._check(_site_request(), SENTRY_REPORT_BAD_REQUEST="0"))

    def test_malformed_report_all_reports(self):
        self.assertFalse(self._check(_root_request(), SENTRY_REPORT_BAD_REQUEST="all"))

    def test_subclass_of_bad_request(self):
        from zExceptions import BadRequest

        class InvalidQuery(BadRequest):
            pass

        self.assertTrue(self._check(_root_request(), InvalidQuery))

    def test_other_exceptions_are_reported(self):
        self.assertFalse(self._check(_root_request(), RuntimeError))
        self.assertFalse(self._check(_root_request(), BadRequest))
        from collective.sentry.capture import is_unreported_bad_request

        self.assertFalse(is_unreported_bad_request(None, _root_request(), {}))

    def test_reads_os_environ_by_default(self):
        from collective.sentry.capture import is_unreported_bad_request
        from zExceptions import BadRequest

        with mock.patch.dict("os.environ", {"SENTRY_REPORT_BAD_REQUEST": "1"}):
            self.assertFalse(is_unreported_bad_request(BadRequest, _root_request()))
        with mock.patch.dict("os.environ", {"SENTRY_REPORT_BAD_REQUEST": ""}):
            self.assertTrue(is_unreported_bad_request(BadRequest, _root_request()))


class TestOnPubFailureBadRequest(unittest.TestCase):
    setUp = TestOnPubFailure.setUp
    tearDown = TestOnPubFailure.tearDown

    def test_skips_unreported_bad_request(self):
        from collective.sentry.capture import on_pub_failure
        from zExceptions import BadRequest

        on_pub_failure(FakePubFailure(BadRequest("bad"), _root_request()))
        sentry_sdk.get_client().flush()
        self.assertEqual(captured_events(self.transport), [])

    def test_captures_bad_request_from_the_site(self):
        from collective.sentry.capture import on_pub_failure
        from zExceptions import BadRequest

        request = _site_request("http://example.org/form")
        on_pub_failure(FakePubFailure(BadRequest("bad"), request))
        sentry_sdk.get_client().flush()
        self.assertEqual(len(captured_events(self.transport)), 1)
