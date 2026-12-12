"""Request-data extraction for Sentry events. Zope-only — no Plone imports."""

from AccessControl.SecurityManagement import getSecurityManager
from AccessControl.users import nobody
from urllib.parse import unquote
from urllib.parse import unquote_plus
from urllib.parse import urlsplit
from zope.globalrequest import getRequest
from ZPublisher.HTTPRequest import record

import re

FILTERED = "[Filtered]"

# Custom extras bypass the SDK's data_collection filters, so credentials are
# filtered here by the name of the field, query parameter or header.
SENSITIVE_NAME = re.compile(
    r"passw|pwd|secret|token|credential|api[-_]?key|_authenticator", re.IGNORECASE
)
SENSITIVE_HEADER = re.compile(
    SENSITIVE_NAME.pattern + r"|auth|cookie|session|^x-forwarded-for$|^x-real-ip$",
    re.IGNORECASE,
)
QUERY_SEPARATOR = re.compile(r"([?&;#\s])")

# When a form cannot be parsed, the local variables of the parser contain the
# raw request body.
FORM_PARSERS = ("ZPublisher.HTTPRequest", "multipart")

# Sentry drops events over 1 MB: a large form must not hide the error.
MAX_VALUE_LENGTH = 8192
MAX_SECTION_LENGTH = 100_000


def _safe(section_fn, request):
    """Isolate section failures: a broken section must never lose the event."""
    try:
        return section_fn(request)
    except Exception as exc:
        return {"error": f"extraction failed: {exc.__class__.__name__}"}


def _truncate(text, length=MAX_VALUE_LENGTH):
    return text if len(text) <= length else text[:length] + "..."


def _filter_value(name, value):
    """The value without credentials, also inside Zope's :record(s) fields."""
    if SENSITIVE_NAME.search(str(name)):
        return FILTERED
    if isinstance(value, record):
        value = value.__dict__
    if isinstance(value, dict):
        return {k: _filter_value(k, v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_filter_value("", v) for v in value]
    return value


def _filter_query(text):
    """Text with a query string, such as a Referer, without credentials."""
    parts = QUERY_SEPARATOR.split(text)
    for index, part in enumerate(parts):
        name, equals, value = part.partition("=")
        if equals and SENSITIVE_NAME.search(unquote_plus(name)):
            parts[index] = f"{name}={FILTERED}"
    return "".join(parts)


def _get_items(items):
    """The repr of each value, filtered and limited in size."""
    result = {}
    length = 0
    for name, value in items:
        name = _truncate(str(name))
        value = _filter_value(name, value)
        result[name] = value if value == FILTERED else _truncate(repr(value))
        length += len(name) + len(result[name])
        if length > MAX_SECTION_LENGTH:
            result["..."] = "Too much data, the rest is left out"
            break
    return result


def _get_form(request):
    return _get_items(request.form.items())


def _get_cookies(request):
    # Only the names: values such as __ac (plone.session) and auth_token
    # (plone.restapi) are bearer credentials.
    return {k: FILTERED for k in request.cookies}


def _get_lazyitems(request):
    return _get_items(request._lazies.items())


def _get_other(request):
    return _get_items(
        (k, v) for k, v in request.other.items() if k not in ("PARENTS", "RESPONSE")
    )


def _get_request_info(request):
    environ = request.environ
    headers = {}
    for key, value in environ.items():
        if key.startswith("HTTP_"):
            name = key[5:].replace("_", "-").title()
        elif key in ("CONTENT_TYPE", "CONTENT_LENGTH"):
            name = key.replace("_", "-").title()
        else:
            continue
        if SENSITIVE_HEADER.search(name):
            headers[name] = FILTERED
        else:
            headers[name] = _truncate(_filter_query(str(value)))
    info = {
        "headers": headers,
        "url": request.getURL(),
        "method": request.method,
        "host": environ.get("REMOTE_ADDR", ""),
    }
    query_string = environ.get("QUERY_STRING")
    if query_string:
        info["query_string"] = _truncate(_filter_query(query_string))
    return info


def _get_user(request):
    user = request.get("AUTHENTICATED_USER", None)
    if user is None:
        user = getSecurityManager().getUser()
    if user is None or user == nobody:
        return {}
    info = {"id": user.getId()}
    # getProperty exists on PAS PropertiedUser (any Plone user), not on
    # plain Zope user folder users.
    get_property = getattr(user, "getProperty", None)
    if get_property is not None:
        info["email"] = get_property("email") or ""
    return info


def _get_transaction_name(request):
    # Behind a reverse proxy PATH_INFO is the VirtualHostMonster path
    # (/VirtualHostBase/https/example.org:443/Plone/VirtualHostRoot/news),
    # ACTUAL_URL is what the visitor asked for. Traversal sets it before its
    # first step; without it (an error before traversal) keep the PATH_INFO
    # name: getURL() is still only the server URL then.
    url = request.get("ACTUAL_URL")
    if url:
        return unquote(urlsplit(url).path) or "/"


def _drop_form_parser_variables(event):
    for key in ("exception", "threads"):
        for value in (event.get(key) or {}).get("values") or ():
            for frame in (value.get("stacktrace") or {}).get("frames") or ():
                if frame.get("module") in FORM_PARSERS:
                    frame.pop("vars", None)


def request_event_processor(event, hint):
    _drop_form_parser_variables(event)
    request = getRequest()
    if request is None:
        return event
    # Replace the transaction name ZopeIntegration took from PATH_INFO when
    # the request started; keep a name the application set itself.
    if event.get("transaction") == request.environ.get("PATH_INFO", "/"):
        name = _safe(_get_transaction_name, request)
        if isinstance(name, str):
            event["transaction"] = name
    if event.get("type") == "transaction":
        # Performance data (sentry_sdk 2.x): the request data belongs to errors.
        return event
    extra = event.setdefault("extra", {})
    extra.setdefault("form", _safe(_get_form, request))
    extra.setdefault("cookies", _safe(_get_cookies, request))
    extra.setdefault("lazy items", _safe(_get_lazyitems, request))
    extra.setdefault("other", _safe(_get_other, request))
    extra.setdefault("request", _safe(_get_request_info, request))
    user_info = _safe(_get_user, request)
    if "error" in user_info:
        extra.setdefault("user", user_info)
    elif user_info:
        extra.setdefault("user", user_info)
        event.setdefault("user", user_info)
    return event
