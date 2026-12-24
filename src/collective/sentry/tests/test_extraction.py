from collective.sentry.tests.utils import captured_events
from collective.sentry.tests.utils import CapturingTransport
from collective.sentry.tests.utils import FakeRequest
from collective.sentry.tests.utils import reset_sentry

import io
import sentry_sdk
import time
import unittest


class BrokenRepr:
    def __repr__(self):
        raise ValueError("no repr for you")


class TestSections(unittest.TestCase):
    def test_form_filters_passwords(self):
        from collective.sentry.extraction import _get_form

        req = FakeRequest(form={"name": "jens", "password": "geheim"})
        form = _get_form(req)
        self.assertEqual(form["name"], "'jens'")
        self.assertNotIn("geheim", str(form))

    def test_cookies_values_filtered(self):
        from collective.sentry.extraction import _get_cookies

        req = FakeRequest(
            cookies={"__ac": "ticket", "auth_token": "jwt", "I18N_LANGUAGE": "nl"}
        )
        cookies = _get_cookies(req)
        self.assertEqual(
            cookies,
            {
                "__ac": "[Filtered]",
                "auth_token": "[Filtered]",
                "I18N_LANGUAGE": "[Filtered]",
            },
        )

    def test_request_info_extracts_http_headers_only(self):
        from collective.sentry.extraction import _get_request_info

        req = FakeRequest(
            environ={
                "REMOTE_ADDR": "10.0.0.1",
                "QUERY_STRING": "a=b",
                "HTTP_USER_AGENT": "UA",
                "CONTENT_TYPE": "text/html",
                "wsgi.input": object(),
                "SERVER_SOFTWARE": "waitress",
            }
        )
        info = _get_request_info(req)
        self.assertEqual(info["headers"]["User-Agent"], "UA")
        self.assertEqual(info["headers"]["Content-Type"], "text/html")
        self.assertNotIn("wsgi.input", info["headers"])
        self.assertNotIn("SERVER_SOFTWARE", info["headers"])
        self.assertEqual(info["url"], "http://nohost/plone/view")
        self.assertEqual(info["method"], "GET")
        self.assertEqual(info["host"], "10.0.0.1")
        self.assertEqual(info["query_string"], "a=b")

    def test_request_info_filters_sensitive_headers(self):
        from collective.sentry.extraction import _get_request_info

        req = FakeRequest(
            environ={
                "REMOTE_ADDR": "10.0.0.1",
                "HTTP_AUTHORIZATION": "Basic dXNlcjpwYXNz",
                "HTTP_COOKIE": "__ac=secret",
                "HTTP_USER_AGENT": "UA",
            }
        )
        info = _get_request_info(req)
        # Custom extra data is filtered independently of SDK data_collection.
        self.assertEqual(info["headers"]["Authorization"], "[Filtered]")
        self.assertEqual(info["headers"]["Cookie"], "[Filtered]")
        self.assertEqual(info["headers"]["User-Agent"], "UA")

    def test_form_filters_credentials(self):
        from collective.sentry.extraction import _get_form

        names = ("Password", "pwd", "client_secret", "reset_token", "api-key")
        form = _get_form(FakeRequest(form=dict.fromkeys(names, "geheim")))
        self.assertEqual(form, dict.fromkeys(names, "[Filtered]"))

    def test_form_filters_credentials_in_records(self):
        from collective.sentry.extraction import _get_form
        from ZPublisher.HTTPRequest import record

        user = record()
        user.name = "jens"
        user.password = "geheim"
        form = _get_form(FakeRequest(form={"user": user, "users": [user]}))
        for value in form.values():
            self.assertIn("jens", value)
            self.assertNotIn("geheim", value)
        # The request itself is untouched.
        self.assertEqual(user.password, "geheim")

    def test_large_value_is_truncated(self):
        from collective.sentry.extraction import _get_form
        from collective.sentry.extraction import MAX_VALUE_LENGTH

        form = _get_form(FakeRequest(form={"text": "x" * 1_000_000, "n" * 9999: 1}))
        self.assertEqual(len(form["text"]), MAX_VALUE_LENGTH + len("..."))
        self.assertLess(max(map(len, form)), 9999)

    def test_registry_cache_is_left_out(self):
        from collective.sentry.extraction import _get_other

        cache = {1: {"plone.site_logo": b"filenameb64:bG9nbw=="}}
        other = _get_other(
            FakeRequest(other={"_plone_registry_cache": cache, "LANGUAGE": "nl"})
        )
        self.assertEqual(other, {"LANGUAGE": "'nl'"})

    def test_many_fields_are_limited(self):
        from collective.sentry.extraction import _get_form

        form = _get_form(FakeRequest(form={f"k{i}": "x" * 50 for i in range(20_000)}))
        self.assertLess(len(str(form)), 150_000)
        self.assertIn("k0", form)
        self.assertIn("...", form)

    def _info(self, **environ):
        from collective.sentry.extraction import _get_request_info

        return _get_request_info(FakeRequest(environ=environ))

    def test_query_string_filters_credentials(self):
        info = self._info(QUERY_STRING="a=b&reset%5Ftoken=geheim&password=geheim&c")
        self.assertEqual(
            info["query_string"],
            "a=b&reset%5Ftoken=[Filtered]&password=[Filtered]&c",
        )

    def test_headers_filter_credentials(self):
        names = ("X_AUTH_TOKEN", "PROXY_AUTHORIZATION", "X_CSRF_TOKEN", "X_REAL_IP")
        info = self._info(**{f"HTTP_{name}": "geheim" for name in names})
        self.assertEqual(set(info["headers"].values()), {"[Filtered]"})

    def test_referer_filters_credentials(self):
        info = self._info(HTTP_REFERER="http://nohost/x?token=geheim&a=b#c")
        self.assertEqual(
            info["headers"]["Referer"], "http://nohost/x?token=[Filtered]&a=b#c"
        )

    def test_long_header_is_filtered_in_linear_time(self):
        # A regular expression that backtracks needs minutes for this.
        start = time.process_time()
        info = self._info(HTTP_X_LONG="x" * 250_000, QUERY_STRING="&" * 250_000)
        self.assertLess(time.process_time() - start, 2)
        self.assertLess(len(info["headers"]["X-Long"]), 10_000)
        self.assertLess(len(info["query_string"]), 10_000)

    def test_safe_isolates_section_failure(self):
        from collective.sentry.extraction import _get_form
        from collective.sentry.extraction import _safe

        req = FakeRequest(form={"bad": BrokenRepr()})
        result = _safe(_get_form, req)
        self.assertEqual(result, {"error": "extraction failed: ValueError"})

    def test_user_without_getproperty(self):
        from collective.sentry.extraction import _get_user

        class PlainZopeUser:
            def getId(self):
                return "zopeadmin"

        req = FakeRequest(other={"AUTHENTICATED_USER": PlainZopeUser()})
        self.assertEqual(_get_user(req), {"id": "zopeadmin"})

    def test_user_with_getproperty(self):
        from collective.sentry.extraction import _get_user

        class PASUser:
            def getId(self):
                return "jens"

            def getProperty(self, name, default=None):
                return "jens@example.org"

        req = FakeRequest(other={"AUTHENTICATED_USER": PASUser()})
        self.assertEqual(_get_user(req), {"id": "jens", "email": "jens@example.org"})


class TestProcessor(unittest.TestCase):
    def _run(self, request, **event):
        from collective.sentry.extraction import request_event_processor

        import zope.globalrequest

        zope.globalrequest.setRequest(request)
        try:
            return request_event_processor({"extra": {}, **event}, {})
        finally:
            zope.globalrequest.clearRequest()

    def test_enriches_event(self):
        event = self._run(FakeRequest(form={"q": "fish"}))
        self.assertEqual(event["extra"]["form"]["q"], "'fish'")
        for key in ("cookies", "lazy items", "other", "request"):
            self.assertIn(key, event["extra"])

    def test_unparsable_form_is_not_in_the_stack_trace(self):
        from collective.sentry.extraction import request_event_processor
        from ZPublisher.HTTPRequest import HTTPRequest
        from ZPublisher.HTTPResponse import HTTPResponse

        truncated_form = (
            b"--b\r\n"
            b'Content-Disposition: form-data; name="__ac_password"\r\n\r\n'
            b"geheim\r\n"
        )
        environ = {
            "REQUEST_METHOD": "POST",
            "SERVER_NAME": "nohost",
            "SERVER_PORT": "80",
            "CONTENT_TYPE": "multipart/form-data; boundary=b",
            "CONTENT_LENGTH": str(len(truncated_form)),
        }
        request = HTTPRequest(io.BytesIO(truncated_form), environ, HTTPResponse())
        with self.assertRaises(Exception) as caught:
            request.processInputs()

        transport = CapturingTransport()
        sentry_sdk.init(
            dsn="https://x@example.com/1",
            transport=transport,
            default_integrations=False,
        )
        self.addCleanup(reset_sentry)
        sentry_sdk.capture_exception(caught.exception)
        with sentry_sdk.new_scope() as scope:
            scope.add_event_processor(request_event_processor)
            sentry_sdk.capture_exception(caught.exception)
        sentry_sdk.get_client().flush()
        unfiltered, filtered = captured_events(transport)
        self.assertIn("geheim", str(unfiltered))
        self.assertNotIn("geheim", str(filtered))

    def test_no_request_data_in_transaction_events(self):
        event = self._run(FakeRequest(form={"q": "fish"}), type="transaction")
        self.assertEqual(event["extra"], {})
        self.assertNotIn("user", event)

    def test_transaction_name_drops_virtual_host_path(self):
        path = "/VirtualHostBase/https/example.org:443/plone/VirtualHostRoot/view"
        request = FakeRequest(
            environ={"PATH_INFO": path},
            other={"ACTUAL_URL": "https://example.org/view"},
        )
        event = self._run(request, transaction=path)
        self.assertEqual(event["transaction"], "/view")

    def test_transaction_name_kept_before_traversal(self):
        path = "/VirtualHostBase/https/example.org:443/plone/VirtualHostRoot/view"
        # No ACTUAL_URL yet: getURL() is only the server URL.
        request = FakeRequest(environ={"PATH_INFO": path}, url="https://example.org")
        event = self._run(request, transaction=path)
        self.assertEqual(event["transaction"], path)

    def test_transaction_name_is_unquoted(self):
        # WSGI decodes PATH_INFO as latin-1, ACTUAL_URL is quoted UTF-8.
        request = FakeRequest(
            environ={"PATH_INFO": "/plone/\xc3\xa9t\xc3\xa9"},
            other={"ACTUAL_URL": "http://nohost/plone/%C3%A9t%C3%A9"},
        )
        event = self._run(request, transaction="/plone/\xc3\xa9t\xc3\xa9")
        self.assertEqual(event["transaction"], "/plone/été")

    def test_transaction_name_set_by_application_is_kept(self):
        request = FakeRequest(environ={"PATH_INFO": "/plone/view"})
        event = self._run(request, transaction="nightly-import")
        self.assertEqual(event["transaction"], "nightly-import")

    def test_no_request_returns_event_unchanged(self):
        from collective.sentry.extraction import request_event_processor

        event = {"extra": {}}
        self.assertIs(request_event_processor(event, {}), event)

    def test_never_drops_event_on_failure(self):
        event = self._run(FakeRequest(form={"bad": BrokenRepr()}))
        self.assertIsNotNone(event)
        self.assertIn("error", event["extra"]["form"])

    def test_respects_existing_keys(self):
        from collective.sentry.extraction import request_event_processor

        import zope.globalrequest

        zope.globalrequest.setRequest(FakeRequest(form={"q": "fish"}))
        try:
            event = {"extra": {"form": {"pre": "set"}}}
            out = request_event_processor(event, {})
            self.assertEqual(out["extra"]["form"], {"pre": "set"})
        finally:
            zope.globalrequest.clearRequest()

    def test_authenticated_user_in_processor(self):
        class PASUser:
            def getId(self):
                return "jens"

            def getProperty(self, name, default=None):
                return "jens@example.org"

        event = self._run(FakeRequest(other={"AUTHENTICATED_USER": PASUser()}))
        self.assertEqual(
            event["extra"]["user"], {"id": "jens", "email": "jens@example.org"}
        )
        self.assertEqual(event["user"], {"id": "jens", "email": "jens@example.org"})

    def test_get_user_failure_in_processor(self):
        class BrokenUser:
            def getId(self):
                raise RuntimeError("getId broken")

        event = self._run(FakeRequest(other={"AUTHENTICATED_USER": BrokenUser()}))
        self.assertEqual(
            event["extra"]["user"], {"error": "extraction failed: RuntimeError"}
        )
        self.assertNotIn("user", event)
