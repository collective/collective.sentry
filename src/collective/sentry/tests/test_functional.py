from collective.sentry.tests.plone_layer import SENTRY_FUNCTIONAL_TESTING
from collective.sentry.tests.utils import captured_events
from collective.sentry.tests.utils import captured_transactions
from plone.app.testing import SITE_OWNER_NAME
from plone.app.testing import SITE_OWNER_PASSWORD
from plone.testing.zope import Browser
from Products.SiteAccess.VirtualHostMonster import VirtualHostMonster
from unittest import mock

import sentry_sdk
import transaction
import unittest


class FunctionalBase(unittest.TestCase):
    layer = SENTRY_FUNCTIONAL_TESTING

    def setUp(self):
        self.portal = self.layer["portal"]
        self.transport = self.layer["sentry_transport"]
        self.transport.envelopes.clear()
        transaction.commit()

    def _browser(self, auth=True):
        # The standard testbrowser calls the ``publish_module`` it imported
        # at module load, like ``Zope2.Startup.run.make_wsgi_app`` does for
        # a real WSGI server, so it never sees a later patch of that name.
        browser = Browser(self.layer["app"])
        browser.handleErrors = True
        browser.raiseHttpErrors = False
        if auth:
            browser.addHeader(
                "Authorization", f"Basic {SITE_OWNER_NAME}:{SITE_OWNER_PASSWORD}"
            )
        return browser

    def _events(self):
        sentry_sdk.get_client().flush()
        return captured_events(self.transport)


class TestBasicCapture(FunctionalBase):
    def test_exception_produces_one_enriched_event(self):
        browser = self._browser()
        browser.open(self.portal.absolute_url() + "/@@sentry-test-boom?q=fish")
        events = self._events()
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["exception"]["values"][-1]["value"], "sentry-test boom")
        self.assertEqual(event["extra"]["form"]["q"], "'fish'")
        for key in ("cookies", "lazy items", "other", "request"):
            self.assertIn(key, event["extra"])
        self.assertEqual(event["user"]["id"], SITE_OWNER_NAME)
        self.assertIn("sentry-test-boom", event["transaction"])

    def test_transaction_name_behind_virtual_host(self):
        self.layer["app"]._setObject("virtual_hosting", VirtualHostMonster())
        transaction.commit()
        browser = self._browser()
        browser.open(
            "http://nohost/VirtualHostBase/https/example.org:443/plone"
            "/VirtualHostRoot/@@sentry-test-boom"
        )
        events = self._events()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["transaction"], "/@@sentry-test-boom")


class TestIgnoredExceptions(FunctionalBase):
    def test_error_log_ignored_exception_sends_nothing(self):
        error_log = self.portal.error_log
        # NotFound is in Plone's default ignored list; assert instead of
        # assuming, so the test fails loudly if defaults change.
        self.assertIn("NotFound", error_log._ignored_exceptions)
        transaction.commit()
        browser = self._browser()
        browser.open(self.portal.absolute_url() + "/@@sentry-test-notfound")
        self.assertEqual(self._events(), [])


class TestIgnoredExceptionsBelowViews(FunctionalBase):
    """The portal's ignored list also applies when PARENTS[0] cannot acquire
    error_log, like a view in front of an image scale or download (#48)."""

    def setUp(self):
        super().setUp()
        error_log = self.portal.error_log
        props = error_log.getProperties()
        self._orig_ignored = props["ignored_exceptions"]
        error_log.setProperties(
            props["keep_entries"],
            props["copy_to_zlog"],
            self._orig_ignored + ("SentryTestIgnored",),
        )
        # Only the portal ignores it, so a lookup that ends at the Zope root
        # is caught as well.
        root_error_log = getattr(self.layer["app"], "error_log", None)
        self.assertNotIn(
            "SentryTestIgnored", getattr(root_error_log, "_ignored_exceptions", ())
        )
        transaction.commit()

    def tearDown(self):
        error_log = self.portal.error_log
        props = error_log.getProperties()
        error_log.setProperties(
            props["keep_entries"], props["copy_to_zlog"], self._orig_ignored
        )
        transaction.commit()

    def _open(self, path):
        self._browser().open(self.portal.absolute_url() + path)
        return self._events()

    def test_ignored_on_view_of_portal(self):
        self.assertEqual(self._open("/@@sentry-test-traverse"), [])

    def test_ignored_on_object_below_view(self):
        self.assertEqual(self._open("/@@sentry-test-traverse/sub"), [])

    def test_ignored_during_traversal(self):
        self.assertEqual(self._open("/@@sentry-test-traverse/fail"), [])

    def test_not_ignored_is_still_captured(self):
        events = self._open("/@@sentry-test-boom")
        self.assertEqual(len(events), 1)


class TestBadRequest(FunctionalBase):
    """BadRequest is reported only when the site's own pages caused it (#71)."""

    def _open(self, referer=None):
        browser = self._browser()
        if referer is not None:
            browser.addHeader("Referer", referer)
        browser.open(self.portal.absolute_url() + "/@@sentry-test-badrequest")
        self.assertEqual(browser.headers["status"], "400 Bad Request")
        return self._events()

    def test_form_zope_cannot_read_sends_nothing(self):
        # A field name that is not UTF-8: processInputs raises BadRequest,
        # before traversal, also with a Referer of the site.
        browser = self._browser()
        browser.addHeader("Referer", self.portal.absolute_url())
        browser.post(
            self.portal.absolute_url(),
            b"\xff=1",
            "application/x-www-form-urlencoded",
        )
        self.assertEqual(browser.headers["status"], "400 Bad Request")
        self.assertEqual(self._events(), [])

    def test_without_referer_sends_nothing(self):
        self.assertEqual(self._open(), [])

    def test_referer_of_another_site_sends_nothing(self):
        self.assertEqual(self._open("https://scanner.example.com/"), [])

    def test_referer_of_the_site_is_reported(self):
        events = self._open(self.portal.absolute_url() + "/news")
        self.assertEqual(len(events), 1)
        self.assertEqual(
            events[0]["exception"]["values"][-1]["value"], "sentry-test bad request"
        )

    def test_report_all(self):
        with mock.patch.dict("os.environ", {"SENTRY_REPORT_BAD_REQUEST": "1"}):
            self.assertEqual(len(self._open()), 1)


class TestLoggingPath(FunctionalBase):
    def test_log_error_event_is_request_enriched(self):
        browser = self._browser()
        browser.open(self.portal.absolute_url() + "/@@sentry-test-log?marker=abc")
        events = self._events()
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["logentry"]["message"], "sentry-test log")
        self.assertIn("sentry-test-log", event["extra"]["request"]["url"])
        self.assertEqual(event["extra"]["form"]["marker"], "'abc'")


class TestScopeIsolation(FunctionalBase):
    def test_no_scope_bleed_between_requests(self):
        browser = self._browser()
        browser.open(self.portal.absolute_url() + "/@@sentry-test-boom?first=1")
        browser.open(self.portal.absolute_url() + "/@@sentry-test-boom")
        events = self._events()
        self.assertEqual(len(events), 2)
        self.assertIn("first", events[0]["extra"]["form"])
        self.assertNotIn("first", events[1]["extra"]["form"])


class TestTracing(FunctionalBase):
    def setUp(self):
        super().setUp()
        self.options = sentry_sdk.get_client().options
        self._sample_rate = self.options["traces_sample_rate"]
        self.options["traces_sample_rate"] = 1.0

    def tearDown(self):
        self.options["traces_sample_rate"] = self._sample_rate

    def _transactions(self):
        sentry_sdk.get_client().flush()
        return captured_transactions(self.transport)

    def test_no_transactions_without_sample_rate(self):
        self.options["traces_sample_rate"] = None
        self._browser().open(self.portal.absolute_url())
        self.assertEqual(self._transactions(), [])

    def test_one_transaction_per_request(self):
        browser = self._browser()
        browser.open(self.portal.absolute_url() + "?q=fish")
        browser.open(self.portal.absolute_url() + "/no-such-page")
        transactions = self._transactions()
        self.assertEqual(
            [(t["name"], t["status"]) for t in transactions],
            [("/plone", 200), ("/plone/no-such-page", 404)],
        )

    def test_no_request_data_in_transactions(self):
        self._browser().open(self.portal.absolute_url() + "?q=fish")
        (transaction_,) = self._transactions()
        for key in ("form", "cookies", "lazy items", "other", "request"):
            self.assertNotIn(key, transaction_["extra"])

    def test_error_shares_the_trace(self):
        self._browser().open(self.portal.absolute_url() + "/@@sentry-test-boom")
        (transaction_,) = self._transactions()
        self.assertEqual(transaction_["status"], 500)
        (event,) = captured_events(self.transport)
        self.assertEqual(
            event["contexts"]["trace"]["trace_id"], transaction_["trace_id"]
        )

    def test_continues_incoming_trace(self):
        trace_id = "771a43a4192642f0b136d5159a501700"
        browser = self._browser()
        browser.addHeader("sentry-trace", f"{trace_id}-1234567890abcdef-1")
        browser.open(self.portal.absolute_url())
        (transaction_,) = self._transactions()
        self.assertEqual(transaction_["trace_id"], trace_id)

    def test_name_behind_virtual_host(self):
        self.layer["app"]._setObject("virtual_hosting", VirtualHostMonster())
        transaction.commit()
        self._browser().open(
            "http://nohost/VirtualHostBase/https/example.org:443/plone"
            "/VirtualHostRoot/"
        )
        (transaction_,) = self._transactions()
        self.assertEqual(transaction_["name"], "/")
