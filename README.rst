collective.sentry
=================

|pypi| |python| |plone| |tests| |qa| |license|

.. |pypi| image:: https://img.shields.io/pypi/v/collective.sentry.svg
   :target: https://pypi.org/project/collective.sentry/
   :alt: Latest release on PyPI

.. |python| image:: https://img.shields.io/pypi/pyversions/collective.sentry.svg
   :target: https://pypi.org/project/collective.sentry/
   :alt: Supported Python versions

.. |plone| image:: https://img.shields.io/pypi/frameworkversions/plone/collective.sentry.svg
   :target: https://pypi.org/project/collective.sentry/
   :alt: Supported Plone versions

.. |tests| image:: https://github.com/collective/collective.sentry/actions/workflows/test-matrix.yml/badge.svg?branch=master
   :target: https://github.com/collective/collective.sentry/actions/workflows/test-matrix.yml
   :alt: Test results

.. |qa| image:: https://github.com/collective/collective.sentry/actions/workflows/meta.yml/badge.svg?branch=master
   :target: https://github.com/collective/collective.sentry/actions/workflows/meta.yml
   :alt: Code quality checks

.. |license| image:: https://img.shields.io/badge/license-GPL--2.0--only-blue.svg
   :target: https://spdx.org/licenses/GPL-2.0-only.html
   :alt: License: GPL-2.0-only

`Sentry <https://sentry.io>`_ error reporting for Zope 5 and 6 and Plone 6.

``collective.sentry`` connects the Zope publisher to the official
`sentry-sdk <https://docs.sentry.io/platforms/python/>`_. Every unhandled
exception and every logged error is reported to Sentry, together with the
request that caused it: the URL, the form data, the request headers and
the user who was logged in. Configuration takes no code: setting
``SENTRY_DSN`` in the environment of the instance is enough.

Features
--------

- Reports unhandled exceptions of the Zope publisher, once per request,
  after Zope has given up retrying (``ConflictError`` retries are not
  reported).
- Reports log records of level ``ERROR`` and above as Sentry events, and
  keeps ``INFO`` records as breadcrumbs of the event.
- Optionally sends log records as
  `Sentry logs <https://docs.sentry.io/platforms/python/logs/>`__.
- Optionally times requests for
  `performance monitoring <https://docs.sentry.io/platforms/python/tracing/>`__,
  continuing the trace of the caller, such as Volto, and
  `profiles <https://docs.sentry.io/platforms/python/profiling/>`__ them.
- Adds the request data to each event, with passwords, cookie values and
  credential headers filtered out.
- Names the Sentry transaction after the URL path the visitor requested,
  also behind a reverse proxy with virtual hosting.
- Respects the exception types the site's ``error_log`` ignores, such as
  ``NotFound`` and ``Unauthorized``.
- Leaves out the ``BadRequest`` errors of scanners and other clients, and
  reports those caused by the site's own pages.
- Works on plain Zope as well as on Plone, with sentry-sdk 2.x and 3.x.


Requirements
------------

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Component
     - Supported versions
   * - Python
     - 3.11, 3.12, 3.13, 3.14 and 3.15
   * - Zope
     - 5 and 6, run through WSGI
   * - Plone
     - 6.2 and 6.3 (optional: plain Zope is supported)
   * - sentry-sdk
     - 2.28 and later, including 3.x
   * - Server
     - Sentry, hosted on sentry.io or self-hosted, for all features.
       Other servers that accept Sentry's protocol may support less; see
       below.

Servers such as `Bugsink <https://www.bugsink.com>`_ accept the errors
only. They drop the logs, traces and profiles the SDK sends, so leave
``SENTRY_ENABLE_LOGS``, ``SENTRY_TRACES_SAMPLE_RATE`` and
``SENTRY_PROFILE_SESSION_SAMPLE_RATE`` unset when you report to one: the
data would cost time to collect and send, and then be thrown away.


Installation
------------

Add ``collective.sentry`` to the requirements of the project, for example::

    pip install collective.sentry

Plone
    Nothing else is needed: Plone loads the package through
    ``z3c.autoinclude``, and the package initializes the SDK from the
    environment as soon as it is imported.

Plain Zope
    Import the package once at startup, for example in the WSGI module::

        import collective.sentry  # noqa: F401

Then set ``SENTRY_DSN`` in the environment of each instance, for example
in ``docker-compose.yml``::

    services:
      backend:
        environment:
          SENTRY_DSN: https://<key>@<host>/<project-id>
          SENTRY_ENVIRONMENT: production

Without ``SENTRY_DSN`` the package does nothing, and logs that Sentry
reporting is disabled.


Configuration
-------------

Environment variables of collective.sentry
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 25 15 60

   * - Variable
     - Default
     - Description
   * - ``SENTRY_DSN``
     - not set
     - The DSN of the Sentry project, from its *Client Keys (DSN)* settings.
       Reporting is enabled only when it is set.
   * - ``SENTRY_ENVIRONMENT``
     - ``production``
     - The environment of the events, for example ``production``,
       ``staging`` or ``development``.
   * - ``SENTRY_PROJECT``
     - not set
     - Added as the tag ``project`` to every event; useful when several
       sites report to one Sentry project.
   * - ``SENTRY_DISABLE``
     - not set
     - Any non-empty value disables reporting, also when ``SENTRY_DSN``
       is set.
   * - ``SENTRY_ENABLE_LOGS``
     - ``false``
     - ``true`` sends log records to Sentry as Sentry logs; see
       `Sentry logs`_. Accepts ``1``, ``true``, ``yes``, ``on`` and
       ``0``, ``false``, ``no``, ``off``.
   * - ``SENTRY_LOGS_LEVEL``
     - ``INFO``
     - The lowest level sent as Sentry logs, as a name (``WARNING``) or a
       number (``30``). Only used when ``SENTRY_ENABLE_LOGS`` is on.
   * - ``SENTRY_TRACES_SAMPLE_RATE``
     - not set
     - The share of requests timed for performance monitoring, from ``0``
       to ``1``, for example ``0.1`` for one request in ten; see
       `Performance monitoring`_. Not set: no requests are timed.
   * - ``SENTRY_PROFILE_SESSION_SAMPLE_RATE``
     - not set
     - The share of instances that profile the timed requests, from ``0``
       to ``1``; see `Profiling`_. Not set: no profiling. Has no effect
       without ``SENTRY_TRACES_SAMPLE_RATE``.
   * - ``SENTRY_INTEGRATIONS``
     - not set
     - Comma-separated dotted names of additional sentry-sdk integration
       classes, which are instantiated without arguments, for example
       ``sentry_sdk.integrations.redis.RedisIntegration``.
   * - ``SENTRY_MAX_LENGTH``
     - SDK default
     - The maximum length of string values in events, passed to the SDK as
       ``max_value_length``.
   * - ``SENTRY_FRONTEND_HOSTS``
     - not set
     - Comma-separated host names of a frontend on its own host, such as
       Volto, for example ``www.example.org``. A ``BadRequest`` with a
       Referer from one of them is reported; see `Bad requests`_.
   * - ``SENTRY_REPORT_BAD_REQUEST``
     - ``false``
     - ``true`` reports every ``BadRequest``; see `Bad requests`_. Accepts
       the same values as ``SENTRY_ENABLE_LOGS``.
   * - ``SENTRY_OPTIONAL``
     - not set
     - Deprecated and ignored: a missing ``SENTRY_DSN`` never raises an
       error. Setting it gives a ``DeprecationWarning``.

A malformed value of ``SENTRY_ENABLE_LOGS``, ``SENTRY_LOGS_LEVEL``,
``SENTRY_TRACES_SAMPLE_RATE``, ``SENTRY_PROFILE_SESSION_SAMPLE_RATE``,
``SENTRY_INTEGRATIONS``, ``SENTRY_MAX_LENGTH`` or
``SENTRY_REPORT_BAD_REQUEST`` stops the instance at
startup with an error that names the variable.

Environment variables read by sentry-sdk
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The SDK itself also reads some variables. The most useful ones:

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Variable
     - Description
   * - ``SENTRY_RELEASE``
     - The release the events belong to, for example a version number or
       a git commit. Sentry uses it to show in which release an error first
       appeared.
   * - ``SENTRY_DEBUG``
     - ``1`` makes the SDK log what it does, to find out why events do not
       arrive.

Settings made at startup
~~~~~~~~~~~~~~~~~~~~~~~~

Besides the variables above, the package initializes the SDK with:

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Setting
     - Value
   * - ``attach_stacktrace``
     - ``True``: logged errors without an exception also get a stack trace.
   * - ``max_breadcrumbs``
     - ``50``, cleared at the start of each request.
   * - Logging integration
     - ``ERROR`` and above as events, ``INFO`` and above as breadcrumbs.
   * - Tag ``instance_name``
     - The last folder of the Zope ``instancehome``, to tell several
       instances on one server apart. Servers and containers are told apart
       by the SDK's ``server_name``, which defaults to the host name.


Sentry logs
-----------

With ``SENTRY_ENABLE_LOGS=true`` the package also sends log records to
Sentry as structured logs, which can be searched next to the errors. This
is independent of the events: logged errors are reported as events either
way.

``SENTRY_LOGS_LEVEL`` sets the lowest level that is sent. A Plone site logs
a lot at ``INFO``, so ``WARNING`` is often the better choice in production;
mind the quota of the Sentry plan::

    SENTRY_ENABLE_LOGS=true
    SENTRY_LOGS_LEVEL=WARNING

The package turns logs on the way the installed sentry-sdk expects: the
``enable_logs`` option for 2.x (``_experiments`` before 2.48) and the level
of the ``LoggingIntegration`` for 3.x.


Performance monitoring
----------------------

With ``SENTRY_TRACES_SAMPLE_RATE`` set, the package times a share of the
requests as Sentry transactions::

    SENTRY_TRACES_SAMPLE_RATE=0.1

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Aspect
     - Behaviour
   * - Transaction
     - One per publishing attempt, with operation ``http.server``. A request
       that Zope retries after a ``ConflictError`` gives one transaction
       per attempt.
   * - Name
     - The URL path the visitor requested, as for the errors. The name has
       source ``url``, so Sentry can group paths of the same shape.
   * - Status
     - The HTTP status of the response. An exception that no exception view
       handles counts as ``500``.
   * - Trace
     - Continued from the ``sentry-trace`` and ``baggage`` headers of the
       caller, for example Volto or a proxy with Sentry. Errors of the
       request belong to the same trace.
   * - Spans
     - Spans of other sentry-sdk integrations, such as outgoing HTTP
       requests, appear inside the transaction.
   * - Request data
     - Transactions carry no form data, cookies or request extras; those
       are added to error events only.

The caller also decides whether a request is sampled: with ``-1`` at the end
of its ``sentry-trace`` header the request is always timed, whatever the
sample rate, and profiled when profiling is on. Anyone can send that header
and use up your Sentry quota, so let the proxy in front of a public site
remove ``sentry-trace`` and ``baggage`` from the requests of visitors. With
Varnish::

    unset req.http.sentry-trace;
    unset req.http.baggage;

If you use `plone-varnish <https://github.com/zestsoftware/plone-varnish>`_,
it is taken care of already.

sentry-sdk 2.x sends the transactions as transaction events, 3.x as spans.
When you initialize the SDK yourself, set ``traces_sample_rate`` or a
``traces_sampler``; the sampling context contains the WSGI environ as
``wsgi_environ``.

Profiling
~~~~~~~~~

A transaction shows that a page is slow; a profile shows in which
functions the time went, such as a catalog query or a page template. With
``SENTRY_PROFILE_SESSION_SAMPLE_RATE`` set as well, the SDK samples the
call stacks of the timed requests about a hundred times per second::

    SENTRY_TRACES_SAMPLE_RATE=0.1
    SENTRY_PROFILE_SESSION_SAMPLE_RATE=1.0

The rate is the share of instances (profiling sessions) that profile, not
of requests: with ``1.0`` every instance profiles the requests
``SENTRY_TRACES_SAMPLE_RATE`` selects. The package sets
``profile_lifecycle`` to ``trace``, so the profiler only runs while a timed
request runs. Profiling is off unless the variable is set.

In a measurement on a request of about 25 ms, timing every request added
about 0.7 ms and profiling it another 0.3 ms, with sentry-sdk 2.x and 3.x.


Initializing the SDK yourself
-----------------------------

The configuration from the environment steps aside when the SDK is already
initialized. Call ``sentry_sdk.init()`` yourself when you need options it
does not offer, for example a ``before_send`` filter for scanner noise. Run
it before Zope loads the package's ZCML: at module level in a policy
package, or in a WSGI filter in ``wsgi.ini``.

With sentry-sdk 3.x::

    import logging
    import sentry_sdk
    from collective.sentry import ZopeIntegration
    from collective.sentry.scrubbing import scrub_event, scrub_log
    from sentry_sdk.integrations.logging import LoggingIntegration

    def before_send(event, hint):
        # your filtering logic
        return scrub_event(event, hint)

    sentry_sdk.init(
        dsn="https://<key>@<host>/<project-id>",
        integrations=[
            ZopeIntegration(),
            LoggingIntegration(
                breadcrumb_level=logging.INFO,
                level=None,
                event_level=logging.ERROR,
            ),
        ],
        before_send=before_send,
        before_send_log=scrub_log,
        ignore_errors=[KeyboardInterrupt],
    )

sentry-sdk 3.x no longer adds the ``LoggingIntegration`` by itself: without
it, logged errors are not reported. With sentry-sdk 2.x, use
``LoggingIntegration(level=logging.INFO, event_level=logging.ERROR)``
instead.

``ZopeIntegration`` adds the request data, the transaction name, the
handling of ignored exceptions and the timing of requests.
``before_send`` is free for your own use, but end it with ``scrub_event``:
the SDK adds the stack of logged errors, with its local variables, after
``ZopeIntegration`` has filtered the event. ``scrub_log`` does the same for
Sentry logs (see `Filtered data`_).


What gets reported
------------------

Events
~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Source
     - Reported as
   * - Unhandled exception in the publisher
     - An event with the exception, reported after the final retry.
   * - Log record of level ``ERROR`` and above
     - An event with the message and a stack trace. The publisher's own
       ``Zope.SiteErrorLog`` records are skipped, as their exceptions are
       already reported.
   * - Log record of level ``INFO`` and above
     - A breadcrumb of the next event in the same request.

Request data
~~~~~~~~~~~~

Each event of a request carries:

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Field
     - Content
   * - Transaction
     - The URL path the visitor requested, such as ``/news/item``, also
       behind a reverse proxy with virtual hosting.
   * - User
     - The id of the logged-in user, and in Plone their email address.
   * - Extra ``request``
     - URL, method, query string, client address and request headers.
   * - Extra ``form``
     - The submitted form fields.
   * - Extra ``cookies``
     - The names of the cookies only.
   * - Extra ``other`` and ``lazy items``
     - The other values of the Zope request.

Filtered data
~~~~~~~~~~~~~

- Form fields, query parameters and variables with the name of a credential
  are replaced by ``[Filtered]``, also inside Zope's ``:record`` fields and
  in the ``Referer`` header: names that contain ``passw``, end in ``pwd``,
  ``secret``, ``token``, ``jwt``, ``credentials`` or ``api_key`` (also
  ``access``, ``auth``, ``private`` and ``secret`` key), and
  ``_authenticator``. Others, such as ``token_count``, are kept.
- The credentials the visitor sent with the request (those form fields, the
  password in a JSON login, login cookies and the ``Authorization`` header)
  are also replaced wherever else their value appears: in messages of
  exceptions and logs, breadcrumbs and local variables.
- In the same places ``password=...``, ``'password': '...'``, ``Bearer ...``
  and the code in the link to reset a password (``/passwordreset/...``) are
  replaced, whoever they belong to.
- Cookie values are never sent: values such as the ``__ac`` cookie of
  plone.session and the ``auth_token`` of plone.restapi log a user in.
- Headers with such a name or one that ends in ``authorization``, ``cookie``
  or ``session``, and ``X-Forwarded-For`` and ``X-Real-Ip``, are replaced by
  ``[Filtered]``, whatever the SDK's own data collection settings are.
- Values longer than 8192 characters are cut off and very large forms are
  shortened: Sentry refuses events over 1 MB.
- When a form cannot be parsed, the local variables of the form parser are
  left out of the stack trace: they contain the raw form.
- The access log (logger ``wsgi``) is not sent as Sentry logs: it contains
  IP addresses and unfiltered query strings.

Not recognized: credentials in free text that did not come with the request
(``cannot log in with hunter2``), and those of the visitor when they are
shorter than 8 characters, because replacing such a short value everywhere
would damage other text. Use your own ``before_send`` or the data scrubbing of
Sentry for those.

Ignored exceptions
~~~~~~~~~~~~~~~~~~

Exception types in the *Ignored exception types* of the site's
``error_log`` (``/error_log/manage_main`` in the ZMI, or the *Errors*
control panel in Plone) are not reported. In Plone the site's own
``error_log`` applies, also for errors on images, downloads and during
traversal.

Bad requests
~~~~~~~~~~~~

Zope answers a request it cannot read with a ``BadRequest`` (400): a form
field name or a path that is not UTF-8, a broken multipart body. Scanners
send many of these, and they are no bug in the site. A ``BadRequest`` is not
reported when:

- it was raised before traversal reached an object below the Zope root,
  such as while Zope reads the form; or
- the request has no Referer from the site itself: no Referer, or one whose
  host is neither the host of the site nor one of
  ``SENTRY_FRONTEND_HOSTS``.

A ``BadRequest`` caused by the site's own pages, such as a form or a
frontend sending input that Plone refuses, comes with their Referer and is
reported. ``SENTRY_REPORT_BAD_REQUEST=true`` reports every ``BadRequest``.
The error log and the access log are not affected.


Migrating from 1.x
------------------

- ``before_send`` is no longer used by this package. Wrappers around
  ``collective.sentry.error_handler.before_send`` can be replaced by a plain
  ``before_send`` passed to your own ``sentry_sdk.init()``.
- ``collective.sentry.error_handler`` is deprecated: it still works, with a
  ``DeprecationWarning``.
- ``SENTRY_INTEGRATIONS`` works again; it was broken since 1.x.
- ``SENTRY_MAX_LENGTH`` now only applies when it is set.
- ``plone.api`` is no longer a dependency; plain Zope 5 is supported.
- Transaction names are now the request path. Review Sentry alert rules
  that filter on the transaction.
- The deprecated ``error_handler.before_send`` shim only adds the request
  data. The ``error_log`` ignore check moved to the capture of the
  exception; this only matters if you call the shim directly.
- ``extra["request"]["headers"]`` now contains proper header names
  (``HTTP_*`` translated, other WSGI environ keys left out, sensitive
  headers filtered) instead of the raw WSGI environ.


Development
-----------

The ``Makefile`` runs the same checks and tests as the CI workflows, with
`uv <https://docs.astral.sh/uv/>`_ and tox:

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Command
     - Effect
   * - ``make install``
     - Creates ``.venv`` with the package and its test dependencies.
   * - ``make test``
     - Runs the tests in ``.venv``.
   * - ``make test-all``
     - Runs the tests on all supported Plone and Python versions, on plain
       Zope 5 and 6 and with sentry-sdk 2.x.
   * - ``make qa``
     - Runs the code quality checks: lint, dependencies, circular imports
       and release readiness.
   * - ``make format``
     - Formats the code according to the Plone conventions.
   * - ``make ci``
     - Runs ``make qa`` and ``make test-all``.
   * - ``make sentry-stack-up``
     - Starts self-hosted Sentry and two Plone 6.2 sites that report to it,
       with sentry-sdk 2.x and 3.x. Docker needs 14 GB of memory and 4 CPUs.
   * - ``make sentry-stack-test``
     - Checks in that Sentry that the errors, logs, traces and profiles of
       the Plone sites arrived. CI does this too.
   * - ``make sentry-stack-down``
     - Removes the Sentry stack and its data.

Add a news fragment in ``news/`` for each change, named after the issue
(``123.bugfix``, ``123.feature``) or starting with ``+`` when there is none.


Support and license
-------------------

- Source code: https://github.com/collective/collective.sentry
- Issues: https://github.com/collective/collective.sentry/issues

``collective.sentry`` was created by Andreas Jung and is maintained by the
Plone community in the GitHub ``collective`` organization. It is licensed
under the GNU General Public License, version 2 only (GPL-2.0-only).
