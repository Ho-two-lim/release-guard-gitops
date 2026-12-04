#!/usr/bin/env bash
# PostgreSQL 이미지의 postgresql-start 훅에서 source합니다.
(
    set -euo pipefail
    shopt -s nullglob dotglob
    export LC_ALL=C
    config_dir=$(dirname "${BASH_SOURCE[0]}")
    files=("$config_dir"/*.sql)
    if (( ${#files[@]} == 0 )); then
        exit 0
    fi

    tmp=$(mktemp -d)
    # 실패하면 이미지가 기동한 임시 서버를 정상 종료합니다. 기동 상태로 종료하면 postmaster.pid가 남아 재시작이 실패합니다.
    cleanup() {
        local status=$?
        if [[ -n ${lock_in:-} ]]; then
            exec {lock_in}>&-
        fi
        rm -rf "$tmp"
        if (( status != 0 )); then
            pg_ctl -D "${PGDATA:-/var/lib/pgsql/data/userdata}" -m fast -w stop > /dev/null 2>&1 || true
        fi
    }
    trap cleanup EXIT
    versions=()
    checksums=()
    for file in "${files[@]}"; do
        name=${file##*/}
        printf -v version '%04d' "$(( ${#versions[@]} + 1 ))"
        if [[ ! $name =~ ^([0-9]{4})_[^/]+\.sql$ || ${BASH_REMATCH[1]} != "$version" ]]; then
            echo "Invalid migration sequence: expected ${version}_*.sql, found $name" >&2
            exit 1
        fi
        cp -- "$file" "$tmp/$version.sql"
        digest=$(sha256sum < "$tmp/$version.sql")
        versions+=("$version")
        checksums+=("${digest%% *}")
    done

    psql_args=(-X --no-password -U postgres -d "$POSTGRESQL_DATABASE" -v ON_ERROR_STOP=1)
    # Keep one session open for the lock while individual migrations use their own transactions.
    coproc MIGRATION_LOCK { stdbuf -oL psql "${psql_args[@]}" -qAt; }
    exec {lock_in}>&"${MIGRATION_LOCK[1]}" {lock_out}<&"${MIGRATION_LOCK[0]}"
    printf '%s\n' 'SELECT pg_advisory_lock(530721, 1);' "SELECT 'locked';" >&"$lock_in"
    locked=
    while IFS= read -r line <&"$lock_out"; do
        if [[ $line == locked ]]; then
            locked=1
            break
        fi
    done
    if [[ -z $locked ]]; then
        echo 'Could not acquire the migration advisory lock.' >&2
        exit 1
    fi

    psql "${psql_args[@]}" -q -c 'CREATE TABLE IF NOT EXISTS public.schema_migrations (
        version text PRIMARY KEY,
        checksum text NOT NULL,
        applied_at timestamptz NOT NULL DEFAULT now()
    );'
    psql "${psql_args[@]}" -qAt -F ' ' \
        -c 'SELECT version, checksum FROM public.schema_migrations' > "$tmp/applied"
    declare -A applied=()
    while read -r version checksum; do
        applied["$version"]=$checksum
    done < "$tmp/applied"

    for index in "${!versions[@]}"; do
        version=${versions[$index]}
        if [[ -v applied[$version] && ${applied[$version]} != "${checksums[$index]}" ]]; then
            echo "Migration checksum mismatch: $version" >&2
            exit 1
        fi
    done

    for index in "${!versions[@]}"; do
        version=${versions[$index]}
        if [[ -v applied[$version] ]]; then
            continue
        fi
        checksum=${checksums[$index]}
        psql "${psql_args[@]}" --single-transaction \
            -f "$tmp/$version.sql" \
            -c "INSERT INTO public.schema_migrations (version, checksum) VALUES ('$version', '$checksum');"
    done
)
