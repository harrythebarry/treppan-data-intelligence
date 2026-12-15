#!/bin/sh
# Rebuild the local development database from nothing: migrate, generate the sample ledger,
# import and publish. Destroys only the database named in DATABASE_ADMIN_URL.
set -e
cd "$(dirname "$0")/.."
DB=$(grep '^DATABASE_ADMIN_URL=' .env | sed 's#.*/##')
HOST=$(grep '^DATABASE_ADMIN_URL=' .env | sed 's#.*@##; s#:.*##')
case "$DB" in tdi_dev*) ;; *) echo "Refusing to reset database '$DB'"; exit 1;; esac
psql -h "$HOST" -d postgres -q -c "DROP DATABASE IF EXISTS $DB WITH (FORCE)" -c "CREATE DATABASE $DB"
uv run python -m app.cli sample
uv run python -m app.cli bootstrap
