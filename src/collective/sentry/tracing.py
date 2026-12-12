"""Performance monitoring: a Sentry transaction per publishing attempt.

Zope-only — no Plone imports.
"""

from collective.sentry.extraction import _get_transaction_name
from collective.sentry.scrubbing import filter_path
from sentry_sdk.consts import OP
from sentry_sdk.tracing_utils import has_tracing_enabled
from sentry_sdk.utils import capture_internal_exceptions

import contextlib
import sentry_sdk

ORIGIN = "auto.http.zope"

# sentry_sdk 3.x has no transactions: a span without a parent is the root.
_SDK_2 = hasattr(sentry_sdk, "start_transaction")


def _trace_headers(environ):
    """The headers that continue a trace from the caller, such as Volto."""
    headers = {}
    for name in ("sentry-trace", "baggage"):
        value = environ.get("HTTP_" + name.upper().replace("-", "_"))
        if value:
            headers[name] = value
    return headers


def _start(environ):
    name = filter_path(environ.get("PATH_INFO", "/"))
    headers = _trace_headers(environ)
    sampling_context = {"wsgi_environ": environ}
    if _SDK_2:
        transaction = sentry_sdk.continue_trace(
            headers, op=OP.HTTP_SERVER, name=name, source="url", origin=ORIGIN
        )
        return sentry_sdk.start_transaction(
            transaction, custom_sampling_context=sampling_context
        )
    sentry_sdk.continue_trace(headers)
    sentry_sdk.get_current_scope().set_custom_sampling_context(sampling_context)
    return sentry_sdk.start_span(
        name=name,
        attributes={
            "sentry.op": OP.HTTP_SERVER,
            "sentry.origin": ORIGIN,
            "sentry.segment.name.source": "url",
        },
        parent_span=None,
    )


def _finish(span, request, status):
    # Traversal has set ACTUAL_URL by now: name the transaction after the
    # requested path, like the errors (see extraction).
    name = _get_transaction_name(request)
    if name:
        span.name = name
    if _SDK_2:
        span.set_http_status(status)
    else:
        span.status = "error" if status >= 400 else "ok"
        span.set_attribute("http.response.status_code", status)


@contextlib.contextmanager
def request_span(request, response):
    """Time one publishing attempt, when tracing is enabled."""
    if not has_tracing_enabled(sentry_sdk.get_client().options):
        yield
        return
    with _start(request.environ) as span:
        status = None
        try:
            yield
        except BaseException:
            # Not handled by an exception view: the WSGI server answers 500.
            status = 500
            raise
        finally:
            with capture_internal_exceptions():
                if status is None:
                    status = response.getStatus()
                _finish(span, request, status)
