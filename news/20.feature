Add ``SENTRY_TRACES_SAMPLE_RATE`` for performance monitoring: each request becomes a Sentry transaction, named after the requested URL path, with the HTTP status of the response, continuing the trace of the caller.
[jladage]
