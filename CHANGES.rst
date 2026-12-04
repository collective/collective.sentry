3.0.1 (2026-12-04)
------------------

Bug fixes:


- Stop sending cookie values to Sentry: only the cookie names are reported. The values included login credentials such as the plone.session ``__ac`` cookie and the plone.restapi ``auth_token``, which anyone with access to the Sentry project could use to log in as that user.
  [jladage] (#54)
- Support sentry-sdk 3.x while keeping 2.x compatibility.
  Sensitive request headers (``Authorization``, ``Cookie`` and the like) in the request extra are now always filtered.
  Before, sentry-sdk 2.x with ``send_default_pii=True`` sent them unfiltered.
  With sentry-sdk 3.x, sites that call ``sentry_sdk.init()`` themselves must add a ``LoggingIntegration`` with ``event_level=logging.ERROR`` to keep reporting logged errors: sentry-sdk 3.x no longer enables it by default.
  See the README for an example.
  @gforcada


3.0.0 (2026-11-23)
------------------

Breaking changes:


- Drop support for Python 3.10, which is out of support, and add Python 3.15.
  [jladage] (#50)


Bug fixes:


- Respect the site's ignored exceptions again for errors on objects that cannot
  acquire error_log, such as image scales, downloads and static resources, and
  for errors during traversal. 2.0 sent these to Sentry, including the
  plone.app.caching Intercepted exception behind every 304 response.
  [jladage] (#48)


Internal:


- Update the configuration with plone/meta 2.13.1 and add a Makefile for common
  tasks.
  [jladage] (#50)


Tests:


- Add functional tests for ignored exceptions below a view and during traversal.
  [jladage] (#48)


2.0.1 (2026-10-23)
------------------

Bug fixes:


- Fix events from a running instance missing all request data (form, cookies,
  request info, user, transaction name) and carrying breadcrumbs of earlier
  requests: wrap ZPublisher.WSGIPublisher.transaction_pubevents instead of
  publish_module, which Zope's make_wsgi_app binds before this package is
  loaded.
  [szakitibi] (#45)


Tests:


- Run the functional tests through the standard plone.testing browser, which
  binds publish_module like make_wsgi_app does, and drop the LateBindingBrowser
  workaround.
  [szakitibi] (#45)


2.0.0 (2026-09-23)
------------------

Breaking changes:


- Rewrite as a proper sentry_sdk ZopeIntegration: per-request isolation
  scope with lazy enrichment, before_send freed for deployers, plone.api
  dependency dropped (plain Zope 5 supported), error_handler deprecated as
  BBB shim. SENTRY_MAX_LENGTH now only applies when explicitly set;
  SENTRY_OPTIONAL is deprecated and ignored.
  [jensens] (#40)


New features:


- Env-var bootstrap yields to a deployer's own sentry_sdk.init();
  SENTRY_INTEGRATIONS works again (silently broken since 2022, #40).
  [jensens] (#40)


Tests:


- Add unit and Plone functional test suites, plus a Zope-only tox env and
  CI job proving the package runs without Plone.
  [jensens] (#40)


Changelog
=========

1.0.0 (2026-06-17)
------------------

Breaking changes:


- Drop support for Plone 5.2 and Python 3.8. (#28)
- Replace ``pkg_resources`` namespace with PEP 420 native namespace.
  Support only Plone 6.2 and Python 3.10+. (#3928)


Bug fixes:


- Handle non exceptions that caused a traceback @gforcada (#29)


Internal:


- Update configuration files.
  Move to src-layout.
  [plone devs]


0.3.3 (unreleased)
------------------

- Nothing changed yet.


0.3.2 (2023-11-07)
------------------

- Fix SENTRY_MAX_LENGTH default value again.
  [Lunga001]

0.3.1 (2023-10-11)
------------------

- Fix SENTRY_MAX_LENGTH default value.
  [folix-01]


0.3.0 (2022-10-06)
------------------

- Add environment var to disable sentry integration. [krissik]


0.2.6 (2022-07-28)
------------------
- Fix a problem on `errorRaisedSubscriber` function that was missing the `exc_info` variable. [thomasmassmann]


0.2.5 (2022/07/26)
------------------

- Add optional environment parameter for Sentry integrations ("SENTRY_INTEGRATIONS", comma separated list)
  [2silver]
- Ensure all exceptions which should be ignored are actually ignored before sending them.
  [thomasmassmann]


0.2.4 (2020/09/07)
------------------

- Ignore exceptions that are ignored in the root Zope error_log.
  [maurits]


0.2.3 (2020/08/05)
------------------
- Fix error handling on zope site root
  [krissik]

0.2.2 (2020/07/13)
------------------
- Add check with error_log ignored_exceptions before send exceptions to sentry
  [eikichi18]

0.2.1 (2020/07/08)
------------------
- Add SENTRY_ENVIRONMENT option.
  [fulv]

0.2.0 (2019/11/28)
------------------
- Add optional environment parameter to set max length of stacktrace ("SENTRY_MAX_LENGTH", default is 512)
  [Thokas]

0.1.7 (2019/10/21)
------------------
- Make collective.sentry configuration optional (do not load if no **SENTRY_DSN**)
  [kiorky]

0.1 (2019/08/15)
----------------

- initial release
