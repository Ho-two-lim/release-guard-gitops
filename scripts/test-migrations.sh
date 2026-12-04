#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
docker info --format '{{.ServerVersion}}' > /dev/null
image=quay.io/sclorg/postgresql-16-c9s@sha256:e8f74f91c4c4502c3311036ba9ab1efdf0739a0a707a6d8c63b1f0dbec3b4f1b
tmp=$(mktemp -d)
container=
cleanup() {
    if [[ -n $container ]]; then
        docker rm -fv "$container" >/dev/null
    fi
    rm -rf "$tmp"
}
trap cleanup EXIT
chmod 755 "$tmp"
cp components/database/run-migrations.sh "$tmp/"
export POSTGRESQL_USER=migration_test POSTGRESQL_DATABASE=migration_test
POSTGRESQL_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_hex(24))')
export POSTGRESQL_PASSWORD

query() {
    docker exec "$container" psql -X -qAt -U postgres -d "$POSTGRESQL_DATABASE" -c "$1"
}
wait_ready() {
    for ((attempt=0; attempt<60; attempt++)); do
        if docker exec "$container" pg_isready -h 127.0.0.1 -q 2>/dev/null; then
            return 0
        fi
        sleep 1
    done
    docker logs "$container" >&2
    return 1
}
expect_failure() {
    local expected=$1
    docker start "$container" >/dev/null
    local status
    status=$(timeout 60 docker wait "$container")
    [[ $status != 0 ]]
    docker logs "$container" 2>&1 | grep -F "$expected" > /dev/null
}

cat > "$tmp/0001_baseline.sql" <<'SQL'
CREATE TABLE sample (id integer PRIMARY KEY);
INSERT INTO sample VALUES (1);
SQL
container=$(docker run -d --user 1001230000:0 \
    -e POSTGRESQL_USER -e POSTGRESQL_DATABASE -e POSTGRESQL_PASSWORD \
    --mount "type=bind,src=$tmp,dst=/opt/app-root/src/postgresql-start,readonly" "$image")
wait_ready
[[ $(query 'SELECT count(*) FROM schema_migrations') == 1 ]]
query 'INSERT INTO sample VALUES (2)'
docker restart "$container" >/dev/null
wait_ready
[[ $(query 'SELECT count(*) FROM sample') == 2 ]]
[[ $(query 'SELECT count(*) FROM schema_migrations') == 1 ]]

docker stop "$container" >/dev/null
echo 'ALTER TABLE sample ADD COLUMN note text;' > "$tmp/0002_expand.sql"
docker start "$container" >/dev/null
wait_ready
[[ $(query 'SELECT count(note) FROM sample') == 0 ]]
[[ $(query 'SELECT count(*) FROM schema_migrations') == 2 ]]

docker stop "$container" >/dev/null
cp "$tmp/0001_baseline.sql" "$tmp/baseline.saved"
echo '-- changed after application' >> "$tmp/0001_baseline.sql"
expect_failure 'Migration checksum mismatch: 0001'
mv "$tmp/baseline.saved" "$tmp/0001_baseline.sql"

cat > "$tmp/0003_retry.sql" <<'SQL'
CREATE TABLE retry_test (id integer);
SELECT 1 / 0;
SQL
expect_failure 'division by zero'
cat > "$tmp/0003_retry.sql" <<'SQL'
CREATE TABLE retry_test (id integer);
INSERT INTO retry_test VALUES (3);
SQL
docker start "$container" >/dev/null
wait_ready
[[ $(query 'SELECT count(*) FROM schema_migrations') == 3 ]]
[[ $(query 'SELECT id FROM retry_test') == 3 ]]
[[ $(query 'SELECT string_agg(id::text, '"'"','"'"' ORDER BY id) FROM sample') == 1,2 ]]
echo 'Migration application, restart, checksum rejection, rollback, retry and data retention passed.'
