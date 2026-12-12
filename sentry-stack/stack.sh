#!/usr/bin/env bash
# Self-hosted Sentry with Plone 6.2, collective.sentry and Volto.
# Sentry needs 14 GB of memory and 4 CPUs for Docker.
set -euo pipefail
cd "$(dirname "$0")"

SELF_HOSTED_VERSION=26.11.0
SENTRY_VOLUMES="sentry-clickhouse sentry-data sentry-kafka sentry-postgres sentry-redis sentry-seaweedfs"
# CI caches these after the migrations, which take a few minutes.
DATABASES=databases.tar.gz
DATABASE_MOUNTS=(-v sentry-clickhouse:/db/clickhouse -v sentry-kafka:/db/kafka -v sentry-postgres:/db/postgres)

install() {
    if [[ -f self-hosted/.installed ]]; then
        return
    fi
    if [[ ! -d self-hosted ]]; then
        # The volumes of self-hosted Sentry have fixed names: don't touch the
        # data of another installation on this machine.
        if docker volume inspect sentry-postgres >/dev/null 2>&1; then
            echo "This machine already has data of a self-hosted Sentry." >&2
            exit 1
        fi
        git clone --quiet --depth 1 --branch "$SELF_HOSTED_VERSION" \
            https://github.com/getsentry/self-hosted.git self-hosted
        # The admin password is known: only listen on this machine.
        sed -i.bak 's/^SENTRY_BIND=.*/SENTRY_BIND=127.0.0.1:9000/' self-hosted/.env
    fi
    if [[ -f $DATABASES ]]; then
        docker run --rm -i "${DATABASE_MOUNTS[@]}" busybox tar -xz -C /db <"$DATABASES"
        export SKIP_SENTRY_MIGRATIONS=1 SKIP_SNUBA_MIGRATIONS=1
    fi
    (cd self-hosted && ./install.sh --skip-user-creation --skip-commit-check \
        --no-report-self-hosted-issues)
    touch self-hosted/.installed
}

save_databases() {
    (cd self-hosted && docker compose stop)
    docker run --rm "${DATABASE_MOUNTS[@]}" busybox tar -cz -C /db . >"$DATABASES"
}

up() {
    install
    # Before Sentry starts: the build of Volto needs memory as well.
    SENTRY_PUBLIC_KEY="" docker compose build plone-sdk2 plone-sdk3 volto
    (cd self-hosted && docker compose up --detach --wait)
    (cd self-hosted && docker compose exec -T web sentry createuser \
        --force-update --superuser --no-input \
        --email admin@example.com --password admin)
    key=$(cd self-hosted && docker compose exec -T postgres psql -U postgres -tAc \
        "SELECT public_key FROM sentry_projectkey WHERE project_id = 1 LIMIT 1")
    printf 'COMPOSE_PROFILES=feature-complete\nSENTRY_PUBLIC_KEY=%s\n' "$key" > .env
    docker compose up --detach --wait --no-deps plone-sdk2 plone-sdk3
    docker compose up --detach --wait --no-deps volto
    echo "Sentry:             http://localhost:9000 (admin@example.com / admin)"
    echo "Plone, sentry-sdk 3: http://localhost:8093/Plone (admin / admin)"
    echo "Plone, sentry-sdk 2: http://localhost:8092/Plone (admin / admin)"
    echo "Volto:              http://localhost:8094 (admin / admin)"
}

run_tests() {
    uvx --with requests pytest -p no:cacheprovider -v \
        --junitxml=reports/junit.xml test_stack.py "$@"
}

down() {
    if [[ ! -d self-hosted ]]; then
        echo "The stack is not installed." >&2
        exit 1
    fi
    (cd self-hosted && docker compose down --volumes --remove-orphans)
    # shellcheck disable=SC2086
    docker volume rm --force $SENTRY_VOLUMES
    rm -rf self-hosted .env reports
}

case "${1:-}" in
    install) install ;;
    save-databases) save_databases ;;
    up) up ;;
    test) shift; run_tests "$@" ;;
    down) down ;;
    *) echo "Usage: $0 install|save-databases|up|test|down" >&2; exit 2 ;;
esac
