#!/usr/bin/env bash
set -euo pipefail
umask 077
api_dir=$(cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(cd -- "$api_dir/../.." && pwd)
export PATH="$(pg_config --bindir):$PATH"
work=$(mktemp -d /tmp/gmdm-tests.XXXXXXXX)
export GOODS_MDM_TEST_SOCKET="$work/socket"
export GOODS_MDM_TEST_PORT=55433
export GOODS_MDM_TEST_DATABASE=goods_mdm_test
export GOODS_MDM_REQUIRE_DB=1
mkdir "$GOODS_MDM_TEST_SOCKET"

finish() {
    if pg_ctl -D "$work/pg" status >/dev/null 2>&1; then
        pg_ctl -D "$work/pg" -m fast -w stop >/dev/null || return
    fi
    find "$work" -depth -delete
}
trap finish EXIT

initdb -D "$work/pg" -U postgres --auth=trust --locale=C.UTF-8 >/dev/null
pg_ctl -D "$work/pg" -l "$work/postgres.log" -w start \
    -o "-c listen_addresses='' -c unix_socket_directories=$GOODS_MDM_TEST_SOCKET -p $GOODS_MDM_TEST_PORT" >/dev/null
sql=(psql -Xq -v ON_ERROR_STOP=1 -U postgres -h "$GOODS_MDM_TEST_SOCKET" -p "$GOODS_MDM_TEST_PORT")
"${sql[@]}" -d postgres <<'SQL'
CREATE ROLE goods_test_app LOGIN;
CREATE ROLE goods_test_ro LOGIN;
CREATE ROLE goods_app NOLOGIN;
CREATE ROLE goods_ro NOLOGIN;
GRANT goods_app TO goods_test_app;
GRANT goods_ro TO goods_test_ro;
CREATE DATABASE goods_mdm_test;
SQL
migrations="$repo/db/migrations/goods-mdm"
"${sql[@]}" -d "$GOODS_MDM_TEST_DATABASE" \
    -f "$api_dir/tests/synthetic/schema.sql" -f "$api_dir/tests/synthetic/seed.sql" \
    -f "$migrations/r43_dq.sql" -f "$migrations/r44_dq_plus.sql" \
    -f "$migrations/r47_name_score_v2.sql" -f "$migrations/r48_dq_rule_version.sql" \
    -f "$migrations/r49_export_queue.sql"
"${sql[@]}" -d "$GOODS_MDM_TEST_DATABASE" <<'SQL'
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO goods_test_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO goods_test_app;
GRANT SELECT ON dq_quarantine, sys_user, mdm_goods, mdm_category TO goods_test_ro;
SQL
cd "$api_dir"
"${PYTHON:-python3}" -m pytest -p no:cacheprovider "$@"
