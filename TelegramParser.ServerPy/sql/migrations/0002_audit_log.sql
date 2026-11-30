-- Migration 0002: tamper-evident audit log (checklist Z1 "Аудит і доступ",
-- П1 "Аудит ІБ"). See TelegramParser.ServerPy/audit_log.py for the
-- hash-chain design this table backs.
--
-- NOT applied automatically and NOT run by anything in this repo. Apply it
-- yourself, against a backed-up database:
--   docker exec -i telegram_parser_db psql -U postgres -d telegram \
--     < TelegramParser.ServerPy/sql/migrations/0002_audit_log.sql
--
-- Independent of migration 0001 (collection provenance) - either can be
-- applied without the other, though both are recommended together.

CREATE TABLE IF NOT EXISTS "AuditLog" (
    "Id" BIGSERIAL PRIMARY KEY,
    "OccurredAtUtc" TIMESTAMPTZ NOT NULL,
    "Actor" TEXT NOT NULL,
    "Operation" TEXT NOT NULL,
    "Resource" TEXT,
    "Status" TEXT NOT NULL,
    "Detail" TEXT,
    "PrevHash" TEXT NOT NULL,
    "Hash" TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_auditlog_occurred ON "AuditLog" ("OccurredAtUtc");
CREATE INDEX IF NOT EXISTS idx_auditlog_operation ON "AuditLog" ("Operation");

COMMENT ON TABLE "AuditLog" IS
    'Hash-chained, append-only. Never UPDATE or DELETE rows here - doing so '
    'is exactly what the chain is meant to make detectable. Verify with '
    'audit_log.verify_chain_rows() (see TelegramParser.ServerPy/audit_log.py).';
