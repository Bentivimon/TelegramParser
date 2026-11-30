-- Migration 0003: per-comment language identification + normalised text +
-- best-effort reply-thread grouping (checklist Z3 "LID & normalisation").
-- See TelegramParser.ServerPy/language_id.py and text_normalize.py for the
-- (pure, dependency-free, unit-tested) logic this backs.
--
-- NOT applied automatically and NOT run by anything in this repo. Apply it
-- yourself, against a backed-up database:
--   docker exec -i telegram_parser_db psql -U postgres -d telegram \
--     < TelegramParser.ServerPy/sql/migrations/0003_language_normalization.sql
--
-- Safe against the existing production Comments rows: all three columns
-- are nullable and have no default, so existing rows get NULL (they
-- predate this capability and are not backfilled or guessed - same
-- policy as Comments.CollectionId from migration 0001). Independent of
-- migrations 0001/0002 - any subset can be applied.

ALTER TABLE "Comments" ADD COLUMN IF NOT EXISTS "Language" TEXT NULL;
ALTER TABLE "Comments" ADD COLUMN IF NOT EXISTS "NormalizedText" TEXT NULL;
ALTER TABLE "Comments" ADD COLUMN IF NOT EXISTS "ThreadId" INTEGER NULL;

CREATE INDEX IF NOT EXISTS idx_comments_language ON "Comments" ("Language");
CREATE INDEX IF NOT EXISTS idx_comments_thread_id ON "Comments" ("ThreadId");

COMMENT ON COLUMN "Comments"."Language" IS
    'uk | ru | en | other | unknown - from language_id.detect_language() at '
    'ingestion time. A rule-based heuristic (see language_id.py docstring), '
    'not a certified classifier - NULL for rows collected before this '
    'migration.';
COMMENT ON COLUMN "Comments"."NormalizedText" IS
    'CommentText after text_normalize.normalize_text() (Unicode NFC, '
    'whitespace/zero-width cleanup). NULL for rows collected before this '
    'migration.';
COMMENT ON COLUMN "Comments"."ThreadId" IS
    'Best-effort reply-thread root: the Telegram message id the reply '
    'chain ultimately replies to (falls back to the parent post id when '
    'Telethon does not expose a top-of-thread id for this message). NULL '
    'for rows collected before this migration, or where it could not be '
    'determined.';
