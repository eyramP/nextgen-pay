#!/bin/bash
# Runs the tests against a throwaway database and Redis, never your own.
# Any arguments go to pytest.
set -euo pipefail
cd "$(dirname "$0")/../.."
PYTHON=${PYTHON:-venv/bin/python}
name="ngpay-test-$$"
trap 'docker rm -f "$name-pg" "$name-redis" >/dev/null 2>&1' EXIT

docker run -d --rm --name "$name-pg" --tmpfs /var/lib/postgresql/data \
  -e POSTGRES_PASSWORD=test -e POSTGRES_DB=nextgen_test -p 127.0.0.1::5432 \
  postgres:16-alpine >/dev/null
docker run -d --rm --name "$name-redis" -p 127.0.0.1::6379 redis:7.0-alpine >/dev/null
port() { docker port "$1" "$2" | head -1 | sed 's/.*://'; }
for _ in $(seq 60); do
  docker exec "$name-pg" psql -h 127.0.0.1 -U postgres -d nextgen_test -c 'select 1' >/dev/null 2>&1 && break
  sleep 0.5
done

export DATABASE_URL="postgresql+asyncpg://postgres:test@127.0.0.1:$(port "$name-pg" 5432)/nextgen_test"
export REDIS_HOST=127.0.0.1 REDIS_PORT="$(port "$name-redis" 6379)"
"$PYTHON" -m pytest "$@"
