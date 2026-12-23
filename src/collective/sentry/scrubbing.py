"""Keep credentials out of the data sent to Sentry. Zope-only."""

from urllib.parse import unquote_plus
from zope.globalrequest import getRequest
from ZPublisher.HTTPRequest import record
from ZPublisher.utils import basic_auth_decode

import json
import re

FILTERED = "[Filtered]"

# Names of form fields, query parameters and variables with a credential. Most
# match at the end only: reset_token is one, token_count is not.
SENSITIVE_NAME = re.compile(
    r"passw"
    r"|(pwd|secret|token|jwt|credentials?)\d*$"
    r"|(^|[_.-])pass\d*$"
    r"|(api|access|auth|private|secret)[-_]?key$"
    r"|^(_authenticator|__ac|randomstring)$",
    re.IGNORECASE,
)
SENSITIVE_HEADER = re.compile(
    SENSITIVE_NAME.pattern
    + r"|authorization$|cookie$|session(-?id)?$|^x-forwarded-for$|^x-real-ip$",
    re.IGNORECASE,
)
SENSITIVE_COOKIE = re.compile(
    SENSITIVE_NAME.pattern + r"|^__ac|session|^_ZopeId$", re.IGNORECASE
)

# In text: password=... and 'password': '...', up to the closing quote.
ASSIGNMENT = re.compile(
    r"""(?<![\w.-])([\w.-]{1,64})(?:=|\\?["']\s{0,3}:\s{0,3})(?=[^\s&;,])"""
)
VALUE = re.compile(
    r"""b?(?P<quote>\\?["'])(?:\\{3}["']|(?!(?P=quote))(?:\\.|[^\\]))*|[^\s"'&;,}]+""",
    re.DOTALL,
)
# Bearer ... and Basic ..., but not "Basic features": a token has capitals or
# digits.
BEARER = re.compile(r"\b(Bearer|Basic) (?=[a-z.~+/_-]*[A-Z0-9=])[\w.~+/=-]{8,}")
# Plone's link to reset a password.
PASSWORD_RESET = re.compile(r"(/passwordreset/)([^/?#\s\"']+)")
QUERY_SEPARATOR = re.compile(r"([?&;#\s])")

# Replacing a shorter value everywhere would damage unrelated text.
MIN_SECRET_LENGTH = 8

# Larger JSON bodies are uploads, not logins.
MAX_BODY_LENGTH = 100_000

# The parts of an event with text from the application or the visitor.
EVENT_KEYS = (
    "breadcrumbs",
    "exception",
    "extra",
    "logentry",
    "message",
    "threads",
    "transaction",
)


def is_sensitive(name):
    # Without Zope's converters, as in password:string.
    return SENSITIVE_NAME.search(str(name).partition(":")[0]) is not None


def filter_value(name, value):
    """The value without credentials, also inside Zope's :record(s) fields."""
    if is_sensitive(name):
        return FILTERED
    if isinstance(value, record):
        value = value.__dict__
    if isinstance(value, dict):
        return {k: filter_value(k, v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [filter_value("", v) for v in value]
    return value


def filter_query(text):
    """Text with a query string, such as a Referer, without credentials."""
    parts = QUERY_SEPARATOR.split(text)
    for index, part in enumerate(parts):
        name, equals, value = part.partition("=")
        if equals and is_sensitive(unquote_plus(name)):
            parts[index] = f"{name}={FILTERED}"
    return "".join(parts)


def filter_path(path):
    return PASSWORD_RESET.sub(rf"\1{FILTERED}", path)


def _filter_assignments(text):
    result = []
    end = 0
    for match in ASSIGNMENT.finditer(text):
        if match.start() < end or not is_sensitive(match.group(1)):
            continue
        value = VALUE.match(text, match.end())
        if value is None:
            continue
        quote = value.group("quote") or ""
        result += [text[end : match.end()], quote, FILTERED]
        end = value.end()
    result.append(text[end:])
    return "".join(result)


def _strings(value):
    if isinstance(value, record):
        value = value.__dict__
    if isinstance(value, dict):
        value = value.values()
    if isinstance(value, (list, tuple, type({}.values()))):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str):
        yield value


def _sensitive_strings(name, value):
    if is_sensitive(name):
        yield from _strings(value)
        return
    if isinstance(value, record):
        value = value.__dict__
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _sensitive_strings(k, v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _sensitive_strings("", v)


def _json_body(request):
    """The body of a plone.restapi request, if the application read it."""
    body = request.other.get("BODY")
    if body and len(body) <= MAX_BODY_LENGTH:
        try:
            return json.loads(body)
        except ValueError:
            pass


def _request_secrets(request):
    """A pattern for the credentials the visitor sent with this request."""
    secrets = set(_sensitive_strings("", request.form))
    secrets.update(_sensitive_strings("", _json_body(request)))
    # Zope moves the Authorization header from the environ to _auth.
    scheme, _, credentials = (getattr(request, "_auth", None) or "").partition(" ")
    secrets.add(credentials.strip())
    if scheme.lower() == "basic":
        secrets.add(basic_auth_decode(request._auth)[1] or "")
    for name, value in request.cookies.items():
        if SENSITIVE_COOKIE.search(name):
            secrets.update(_strings(value))
    # Traversal keeps the parts of the path in lists.
    secrets.update(
        match.group(2)
        for match in PASSWORD_RESET.finditer(request.environ.get("PATH_INFO", ""))
    )
    secrets = {s for s in secrets if len(s) >= MIN_SECRET_LENGTH}
    if secrets:
        longest_first = sorted(secrets, key=len, reverse=True)
        return re.compile("|".join(map(re.escape, longest_first)))


def _scrub(data, secrets):
    if isinstance(data, str):
        if secrets is not None:
            data = secrets.sub(FILTERED, data)
        data = BEARER.sub(rf"\1 {FILTERED}", data)
        return _filter_assignments(filter_path(data))
    if isinstance(data, dict):
        return {
            k: (
                FILTERED
                if isinstance(v, str) and is_sensitive(k)
                else _scrub(v, secrets)
            )
            for k, v in data.items()
        }
    if isinstance(data, (list, tuple)):
        return [_scrub(v, secrets) for v in data]
    return data


def _scrub_keys(data, keys):
    request = getRequest()
    secrets = None
    if request is not None:
        try:
            secrets = _request_secrets(request)
        except Exception:
            # A broken request must not lose the event; the patterns still work.
            pass
    for key in keys:
        if key in data:
            data[key] = _scrub(data[key], secrets)
    return data


def scrub_event(event, hint=None):
    """A before_send for sentry_sdk.init().

    The event processor of ZopeIntegration calls it too, but the SDK adds the
    stack of a logged error, with its local variables, after that.
    """
    return _scrub_keys(event, EVENT_KEYS)


def scrub_log(log, hint):
    """A before_send_log for sentry_sdk.init()."""
    return _scrub_keys(log, ("body", "attributes"))
