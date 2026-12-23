from collective.sentry.tests.utils import FakeRequest

import time
import unittest
import zope.globalrequest


class TestNames(unittest.TestCase):
    def test_credentials(self):
        from collective.sentry.scrubbing import is_sensitive

        for name in (
            "password",
            "__ac_password",
            "new_password2",
            "password:string",
            "pwd",
            "smtp_pass",
            "form.widgets.smtp_pass",
            "client_secret",
            "reset_token",
            "accessToken",
            "api-key",
            "secret_key",
            "_authenticator",
            "randomstring",
        ):
            self.assertTrue(is_sensitive(name), name)

    def test_ordinary_names(self):
        from collective.sentry.scrubbing import is_sensitive

        for name in (
            "token_count",
            "tokenizer",
            "secretary",
            "author",
            "authors",
            "authenticated",
            "key",
            "keywords",
            "monkey",
            "bypass",
            "compass",
            "pass_count",
            "session_title",
        ):
            self.assertFalse(is_sensitive(name), name)

    def test_ordinary_headers(self):
        from collective.sentry.scrubbing import SENSITIVE_HEADER

        for name in ("User-Agent", "Accept", "Origin", "X-Author", "Host"):
            self.assertIsNone(SENSITIVE_HEADER.search(name), name)


class TestScrub(unittest.TestCase):
    def _scrub(self, text, **request):
        from collective.sentry.scrubbing import scrub_event

        zope.globalrequest.setRequest(FakeRequest(**request))
        try:
            return scrub_event({"message": text})["message"]
        finally:
            zope.globalrequest.clearRequest()

    def test_values_the_visitor_sent(self):
        text = "cannot bind jens with geheim-123 (ticket-456)"
        self.assertEqual(
            self._scrub(
                text,
                form={"user": {"password": "geheim-123"}, "name": "jens"},
                cookies={"__ac": "ticket-456"},
            ),
            "cannot bind jens with [Filtered] ([Filtered])",
        )

    def test_authorization_header(self):
        from collective.sentry.scrubbing import scrub_event

        for auth in ("Basic amVuczpnZWhlaW0tMTIz", "basic amVuczpnZWhlaW0tMTIz"):
            request = FakeRequest()
            request._auth = auth
            zope.globalrequest.setRequest(request)
            self.addCleanup(zope.globalrequest.clearRequest)
            self.assertEqual(
                scrub_event({"message": "geheim-123 amVuczpnZWhlaW0tMTIz"}),
                {"message": "[Filtered] [Filtered]"},
            )

    def test_password_reset_code_in_traversal(self):
        self.assertEqual(
            self._scrub(
                "['0123456789abcdef', 'passwordreset']",
                environ={"PATH_INFO": "/passwordreset/0123456789abcdef"},
            ),
            "['[Filtered]', 'passwordreset']",
        )

    def test_json_login(self):
        for body in (b'{"login": "jens", "password": "geheim-123"}', b"[", b"1"):
            text = self._scrub("jens geheim-123", other={"BODY": body})
            self.assertEqual("geheim-123" in text, b"geheim" not in body)

    def test_short_and_ordinary_values_are_kept(self):
        text = "a page about nl and ordinary-text"
        self.assertEqual(
            self._scrub(
                text,
                form={"password": "a", "title": "ordinary-text"},
                cookies={"I18N_LANGUAGE": "nl", "theme": "ordinary-text"},
            ),
            text,
        )

    def test_assignments(self):
        for text, expected in (
            ("GET /x?token=abc&a=b", "GET /x?token=[Filtered]&a=b"),
            ("{'password': 'abc', 'a': 'b'}", "{'password': '[Filtered]', 'a': 'b'}"),
            ('{"api_key": "abc"}', '{"api_key": "[Filtered]"}'),
            ("sent Bearer eyJhbGciOi.x", "sent Bearer [Filtered]"),
            ("password='my secret, really' n='1'", "password='[Filtered]' n='1'"),
            (r"{\"token\": \"a\\\"b\"}", r"{\"token\": \"[Filtered]\"}"),
            ("note='token=abc'", "note='token=[Filtered]'"),
        ):
            self.assertEqual(self._scrub(text), expected)

    def test_ordinary_text_is_kept(self):
        for text in (
            "invalid token: unexpected end of file",
            "token_count=3, author='jens'",
            "Basic features of the password form",
            "password=",
        ):
            self.assertEqual(self._scrub(text), text)

    def test_password_reset_link(self):
        self.assertEqual(
            self._scrub("https://example.org/nl/passwordreset/abc123?userid=jens"),
            "https://example.org/nl/passwordreset/[Filtered]?userid=jens",
        )

    def test_local_variables(self):
        from collective.sentry.scrubbing import scrub_event

        frame = {"function": "bind", "vars": {"data": {"password": "'abc'", "n": "1"}}}
        event = {"exception": {"values": [{"stacktrace": {"frames": [frame]}}]}}
        (value,) = scrub_event(event)["exception"]["values"]
        self.assertEqual(
            value["stacktrace"]["frames"][0]["vars"]["data"],
            {"password": "[Filtered]", "n": "1"},
        )

    def test_broken_request_does_not_lose_the_event(self):
        self.assertEqual(
            self._scrub("token=abc", form={1: object()}, cookies={None: "x"}),
            "token=[Filtered]",
        )

    def test_log(self):
        from collective.sentry.scrubbing import scrub_log

        log = scrub_log(
            {"body": "token=abc", "attributes": {"password": "abc", "n": 1}}, {}
        )
        self.assertEqual(log["body"], "token=[Filtered]")
        self.assertEqual(log["attributes"], {"password": "[Filtered]", "n": 1})

    def test_long_text_is_fast(self):
        start = time.process_time()
        for text in (
            "a" * 500_000,
            "a=" * 250_000,
            "'" * 500_000,
            "Basic " * 80_000,
            "token='" * 70_000,
        ):
            self._scrub(text)
        self.assertLess(time.process_time() - start, 5)
