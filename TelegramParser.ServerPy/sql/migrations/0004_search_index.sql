-- Migration 0004: full-text search index over Comments (checklist Z3/D3.1
-- "пошукові індекси" - text/metadata indexes, filters, search).
--
-- NOT applied automatically and NOT run by anything in this repo. Apply it
-- yourself, against a backed-up database:
--   docker exec -i telegram_parser_db psql -U postgres -d telegram \
--     < TelegramParser.ServerPy/sql/migrations/0004_search_index.sql
--
-- Independent of migrations 0001-0003 (collection provenance, audit log,
-- LID/normalisation), though normalisation (0003) makes the indexed text
-- slightly cleaner (NormalizedText is preferred when present; CommentText
-- is used as a fallback so this migration does not actually require 0003
-- to already be applied - COALESCE handles both orders).
--
-- 'simple' text search configuration is used deliberately, not 'english'
-- or 'russian': this data is a mix of Ukrainian/Russian/English comments
-- (see Comments.Language, migration 0003), and 'simple' does no
-- stemming/stopword removal in any language - it tokenizes and lowercases
-- only. This avoids silently mis-stemming non-English text while 'english'
-- is active, at the cost of not stemming English text either. Revisit if
-- per-language search quality (not just correctness) becomes a priority.
--
-- Unlike migrations 0001-0003, a missing SearchVector column here is
-- designed to degrade gracefully: CommentsRepository.search() catches the
-- resulting DB error and falls back to a plain (slower, unranked) ILIKE
-- scan over CommentText - see repositories.py. Comment collection itself
-- does not touch this column at all, so applying this migration late does
-- not risk breaking ingestion the way migrations 0001/0003 do.

ALTER TABLE "Comments" ADD COLUMN IF NOT EXISTS "SearchVector" tsvector
    GENERATED ALWAYS AS (to_tsvector('simple', coalesce("NormalizedText", "CommentText", ''))) STORED;

CREATE INDEX IF NOT EXISTS idx_comments_search_vector ON "Comments" USING GIN ("SearchVector");
CREATE INDEX IF NOT EXISTS idx_comments_channel ON "Comments" ("ChannelUserName");

COMMENT ON COLUMN "Comments"."SearchVector" IS
    'Generated (STORED) tsvector over coalesce(NormalizedText, CommentText, '
    ''''') using the ''simple'' text search configuration - see this '
    'migration file''s header comment for why ''simple'' was chosen over a '
    'language-specific configuration. Never written to directly by '
    'application code; Postgres recomputes it automatically whenever '
    'CommentText/NormalizedText change.';
