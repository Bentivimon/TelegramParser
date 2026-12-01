#!/usr/bin/env bash
# Applies all prepared migrations (0001-0005), in order, against the
# running `telegram_parser_db` container.
#
# NOT run by anything automatically - this script exists so you don't
# have to retype the four `docker exec ... psql ... < file` commands by
# hand, not to run them for you. Review it, then run it yourself:
#
#   bash TelegramParser.ServerPy/sql/migrations/apply_all.sh
#
# Prerequisites:
# - the `postgres` container (telegram_parser_db) is up and reachable
# - the database has already been created with the ORIGINAL
#   sql/create_tables.sql (a fresh DB) - these are ALTER/CREATE IF NOT
#   EXISTS migrations against an existing Comments/CollectionRuns/etc.
#   schema, not a from-scratch schema creator
# - the database has been backed up first (see docs/backup_recovery.md)
#
# Every migration file is individually idempotent (CREATE TABLE IF NOT
# EXISTS / ADD COLUMN IF NOT EXISTS / CREATE INDEX IF NOT EXISTS), so
# re-running this script against a database that already has some or all
# of them applied is safe - it will simply do nothing for the parts
# already present.
#
# IMPORTANT (see docs/installation.md): once 0001 and 0003 are applied,
# restart management-app so its code picks up the new columns - and NOT
# before, since the Comments INSERT always sets CollectionId/Language/
# NormalizedText/ThreadId and will fail outright if those columns don't
# exist yet. 0002, 0004 and 0005 are safe to apply at any time (audit
# log, search and the topic write-back all degrade gracefully if
# missing).

set -euo pipefail

CONTAINER="${TELEGRAM_PARSER_DB_CONTAINER:-telegram_parser_db}"
DB="${TELEGRAM_PARSER_DB_NAME:-telegram}"
DB_USER="${TELEGRAM_PARSER_DB_USER:-postgres}"
MIGRATIONS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Applying migrations in $MIGRATIONS_DIR against container '$CONTAINER', database '$DB'..."
echo

for f in "$MIGRATIONS_DIR"/000*.sql; do
    echo "=== $(basename "$f") ==="
    docker exec -i "$CONTAINER" psql -U "$DB_USER" -d "$DB" -v ON_ERROR_STOP=1 < "$f"
    echo
done

echo "All migrations applied. Verify with:"
echo "  docker exec -it $CONTAINER psql -U $DB_USER -d $DB -c '\\d Comments'"
echo "  docker exec -it $CONTAINER psql -U $DB_USER -d $DB -c '\\d AuditLog'"
