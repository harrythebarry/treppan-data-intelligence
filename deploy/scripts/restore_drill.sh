#!/bin/sh
# Restore the latest backup into a scratch database and run the data oracle against it. Proves a backup is usable.
# It never touches the live database: the scratch name must start with tdi_test_, and it is dropped at the end.
#
# Environment: PGHOST PGPORT PGUSER PGPASSWORD (a role that can create databases), BACKUP_ALIAS, BACKUP_BUCKET,
# SOURCE_DB (the database the backups are named after) and ENGINE_DIR (the engine folder, with DATABASE_URL,
# DATABASE_ADMIN_URL and ANALYTICS_DATABASE_URL naming SCRATCH_DB). The oracle step runs
# `python -m scripts.verify_data` in ENGINE_DIR; set ORACLE=skip to restore only.
set -eu
: "${SOURCE_DB:?set SOURCE_DB}"
ALIAS="${BACKUP_ALIAS:-tdi}"; BUCKET="${BACKUP_BUCKET:-tdi-backups}"
SCRATCH_DB="${SCRATCH_DB:-tdi_test_restore_$(date -u +%Y%m%d%H%M%S)}"
case "$SCRATCH_DB" in
  tdi_test_*) ;;
  *) echo "Refusing scratch database '$SCRATCH_DB': the name must start with tdi_test_" >&2; exit 1;;
esac
TMP="$(mktemp -d)"
cleanup() {
  psql -d postgres -q -c "DROP DATABASE IF EXISTS $SCRATCH_DB WITH (FORCE)" || true
  rm -r "$TMP"
}
trap cleanup EXIT
LATEST="$(mc ls "$ALIAS/$BUCKET/$SOURCE_DB/" | awk '{print $NF}' | sort | tail -n 1)"
[ -n "$LATEST" ] || { echo "No backup found under $BUCKET/$SOURCE_DB" >&2; exit 1; }
echo "restoring $LATEST into $SCRATCH_DB"
mc cp "$ALIAS/$BUCKET/$SOURCE_DB/$LATEST" "$TMP/restore.dump"
psql -d postgres -q -c "CREATE DATABASE $SCRATCH_DB"
psql -d "$SCRATCH_DB" -q -c "CREATE EXTENSION IF NOT EXISTS vector"
pg_restore --no-owner --exit-on-error -d "$SCRATCH_DB" "$TMP/restore.dump"
# A restored database has no planner statistics; without them the checks run into the time limit.
vacuumdb --analyze-only --quiet "$SCRATCH_DB"
if [ "${ORACLE:-run}" = "skip" ]; then echo "restore_ok (oracle skipped)"; exit 0; fi
: "${ENGINE_DIR:?set ENGINE_DIR to run the oracle}"
(cd "$ENGINE_DIR" && python -m scripts.verify_data)
echo "restore_drill_ok $LATEST"
