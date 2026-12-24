Do not report a ``BadRequest`` raised before traversal, such as a form Zope cannot read, or on a request without a Referer from the site itself: these come from scanners, not from bugs in the site.
A ``BadRequest`` with a Referer of the site, or of a frontend host in the new ``SENTRY_FRONTEND_HOSTS``, is still reported.
``SENTRY_REPORT_BAD_REQUEST=true`` reports all of them again.
[jladage]
