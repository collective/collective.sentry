# syntax=docker/dockerfile:1
ARG VOLTO_VERSION=19.8.3
FROM plone/frontend-builder:${VOLTO_VERSION} AS builder

# The branch with tracing, until it is released:
# https://github.com/collective/volto-sentry/pull/15
ARG VOLTO_SENTRY_REF=14-tracing
ADD --chown=node https://github.com/collective/volto-sentry.git#${VOLTO_SENTRY_REF}:packages/volto-sentry /app/packages/volto-sentry
COPY --chown=node sentry-test /app/packages/sentry-test
COPY --chown=node volto.config.js /app/

RUN <<EOT
    set -e
    npm pkg set "dependencies.@plone-collective/volto-sentry=workspace:*" "dependencies.sentry-test=workspace:*"
    pnpm install --no-frozen-lockfile
    pnpm build
    CI=1 pnpm install --prod
EOT

FROM plone/frontend-prod-config:${VOLTO_VERSION}
COPY --from=builder /app/ /app/
