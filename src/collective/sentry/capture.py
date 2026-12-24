"""Exception capture for the Zope publisher. Zope-only — no Plone imports."""

from urllib.parse import urlsplit
from zExceptions import BadRequest
from zope.component import adapter
from zope.component.hooks import getSite
from ZPublisher.interfaces import IPubFailure

import os
import sentry_sdk

TRUE = ("1", "true", "yes", "on")
FALSE = ("", "0", "false", "no", "off")


def _find_error_log(request):
    """The error_log whose settings apply to this request.

    First the error_log of the site the request traversed into (the Plone
    portal). request.PARENTS[0] alone is not enough there: below a view,
    such as an image scale below @@images, it is that view, which cannot
    acquire error_log; and when traversal fails, PARENTS is still in
    traversal order, so PARENTS[0] is the Zope root.

    Without a site (plain Zope), acquire it from request.PARENTS[0], which
    finds the root Products.SiteErrorLog instance.
    """
    error_log = getattr(getSite(), "error_log", None)
    if error_log is not None:
        return error_log
    parents = getattr(request, "PARENTS", None) or []
    context = parents[0] if parents else None
    return getattr(context, "error_log", None) if context is not None else None


def should_ignore(exc_type, request):
    """True if the site's error_log lists this exception type as ignored."""
    if exc_type is None:
        return False
    try:
        ignored = getattr(_find_error_log(request), "_ignored_exceptions", ())
    except Exception:
        # The database can be what failed. Report the error, and don't let
        # this handler replace it.
        return False
    return exc_type.__name__ in ignored


def report_all_bad_requests(environ):
    """True when SENTRY_REPORT_BAD_REQUEST asks to report every BadRequest."""
    raw = environ.get("SENTRY_REPORT_BAD_REQUEST", "").strip().lower()
    if raw not in TRUE + FALSE:
        raise RuntimeError(
            "Environment variable SENTRY_REPORT_BAD_REQUEST is malformed "
            f"(expected true or false): {raw}"
        )
    return raw in TRUE


def _host(url):
    try:
        return urlsplit(url).hostname
    except ValueError:
        return None


def _before_traversal(request):
    """True when the request failed before traversal got past the root.

    Zope sets PARENTS to the application before it reads the form, and
    traversal adds an object for each step; PUBLISHED is set at its end.
    """
    parents = getattr(request, "PARENTS", None) or []
    return len(parents) <= 1 and request.get("PUBLISHED") is None


def _same_site_referer(request, environ):
    """True when the Referer is a page of this site or of its frontend."""
    referer = getattr(request, "environ", {}).get("HTTP_REFERER", "")
    host = _host(referer) if referer else None
    if not host:
        return False
    frontend_hosts = environ.get("SENTRY_FRONTEND_HOSTS", "")
    hosts = {part.strip().lower() for part in frontend_hosts.split(",")}
    hosts.add(_host(request.get("SERVER_URL", "")))
    return host in hosts


def is_unreported_bad_request(exc_type, request, environ=None):
    """True for a BadRequest that is not a bug in the site.

    A BadRequest raised before traversal (a form or path Zope cannot read)
    or on a request without a Referer from the site itself comes from a
    client, mostly a scanner. One caused by the site's own pages comes with
    their Referer, and is reported.
    """
    if exc_type is None or not issubclass(exc_type, BadRequest):
        return False
    environ = os.environ if environ is None else environ
    try:
        if report_all_bad_requests(environ):
            return False
    except RuntimeError:
        # The bootstrap stops at a malformed value; without it, report.
        return False
    return _before_traversal(request) or not _same_site_referer(request, environ)


@adapter(IPubFailure)
def on_pub_failure(event):
    """IPubFailure handler; registered by ZopeIntegration.setup_once().

    BBB: the @adapter decorator lets ZCML register this with a bare
    <subscriber handler="..."/> (no for=), matching 1.x's
    errorRaisedSubscriber.
    """
    if getattr(event, "retry", False):
        # Zope republishes (e.g. ConflictError retries); only the final
        # failure is worth reporting.
        return
    exc_info = event.exc_info
    if should_ignore(exc_info[0], event.request) or is_unreported_bad_request(
        exc_info[0], event.request
    ):
        return
    sentry_sdk.capture_exception(exc_info)
