Add ``SENTRY_TRACES_SAMPLE_RATE`` for performance monitoring: each request becomes a Sentry transaction, named after the requested URL path, with the HTTP status of the response, continuing the trace of the caller.
Add ``SENTRY_PROFILE_SESSION_SAMPLE_RATE`` to profile the timed requests; profiling is off by default.
[jladage]
