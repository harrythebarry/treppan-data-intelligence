#!/bin/sh
# Back up the engine database to object storage. The production path is the CronJob `db-backup`
# (deploy/k8s/base/cronjobs.yaml), which does the same steps in two containers. This script is the manual and local
# path. Needs pg_dump, pg_restore and the MinIO client `mc` on PATH.
#
# Environment: PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE (the admin role), and
#   BACKUP_ALIAS    an `mc alias` already configured (default: tdi)
#   BACKUP_BUCKET   bucket for backups (default: tdi-backups)
#   BACKUP_KEEP     how many dumps to keep (default: 14)
# Writes <bucket>/<database>/<UTC timestamp>.dump (custom format).
set -eu
: "${PGDATABASE:?set PGDATABASE}"
ALIAS="${BACKUP_ALIAS:-tdi}"; BUCKET="${BACKUP_BUCKET:-tdi-backups}"; KEEP="${BACKUP_KEEP:-14}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
TMP="$(mktemp -d)"
trap 'rm -r "$TMP"' EXIT
pg_dump --format=custom --no-owner --file="$TMP/$STAMP.dump" "$PGDATABASE"
# Refuse an empty or truncated dump: pg_restore must be able to list it.
pg_restore --list "$TMP/$STAMP.dump" > /dev/null
mc cp "$TMP/$STAMP.dump" "$ALIAS/$BUCKET/$PGDATABASE/$STAMP.dump"
mc ls "$ALIAS/$BUCKET/$PGDATABASE/" | awk '{print $NF}' | sort | head -n "-$KEEP" | while read -r old; do
  [ -n "$old" ] && mc rm "$ALIAS/$BUCKET/$PGDATABASE/$old"
done
echo "backup_done $PGDATABASE/$STAMP.dump"
