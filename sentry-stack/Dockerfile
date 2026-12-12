FROM plone/plone-backend:6.2

ARG SENTRY_SDK=sentry-sdk
COPY . /src/collective.sentry
RUN /app/bin/pip install --no-cache-dir -c /app/constraints.txt "${SENTRY_SDK}" /src/collective.sentry

# The views of the functional tests, to trigger errors, logs and slow requests.
RUN echo '<include package="collective.sentry.tests" file="testing.zcml" />' \
    > /app/etc/package-includes/collective.sentry.tests-configure.zcml
