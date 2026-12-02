-- Migration 0005: keyword/topic modelling (TF-IDF + NMF) persisted
-- per-comment, closing the "TF-IDF/NMF, keywords/topics" half of
-- checklist Z3's combined line (LID/normalisation/thread_id are already
-- in migration 0003 - this is the remaining piece).
--
-- NOT applied automatically and NOT run by anything in this repo. Apply
-- it yourself, against a backed-up database (same pattern as 0001-0004):
--   docker exec -i telegram_parser_db psql -U postgres -d telegram \
--     < TelegramParser.ServerPy/sql/migrations/0005_topics.sql
--
-- Degrades gracefully if NOT applied: management-app's write-back of
-- topic assignments (see TelegramParser.ServerPy/analytics_topics_writeback.py,
-- called from telegram_management_service.py's run_data_analysis_async())
-- is wrapped in try/except and simply skips itself, logging a warning,
-- if the "Topics" table or "Comments"."TopicId" column does not exist
-- yet - the rest of the analysis (CSV/graph outputs, produced by
-- TelegramParser.ChannelAudience, which under Z1-OFFLINE-DMZ only
-- writes the raw topic_assignments.json file management-app reads, not
-- Postgres itself - see that service's analytics_topics.py) is
-- unaffected either way. Independent of migrations 0001-0004 - any
-- subset can be applied, in any order.
--
-- Design note: topics are re-fit by TelegramParser.ChannelAudience on
-- every /analyze run (TfidfVectorizer + NMF, see topic_model_nmf_better()
-- in that service's app.py) - a topic's numeric id and keyword set are
-- NOT stable identities across runs, only within one run. Each row here
-- is therefore scoped to one AnalysisRunId (the run_id
-- analytics_provenance.write_provenance_manifest() already generates for
-- that same run's provenance.json), and "Comments"."TopicId" reflects
-- only the MOST RECENT run that covered that comment's channel - a
-- re-run overwrites the previous assignment for the channels it covers,
-- by design (this is a current best-effort labelling, not a historical
-- record of every past assignment).

CREATE TABLE IF NOT EXISTS "Topics" (
    "TopicId" BIGSERIAL PRIMARY KEY,
    "AnalysisRunId" UUID NOT NULL,
    "ChannelUserName" TEXT NOT NULL,
    "TopicIndex" INTEGER NOT NULL,   -- the 0-based topic index NMF assigned within this run
    "Keywords" TEXT NOT NULL,        -- comma-separated top terms, as topic_model_nmf_better() produces
    "CreatedAtUtc" TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_topics_run_channel ON "Topics" ("AnalysisRunId", "ChannelUserName");

ALTER TABLE "Comments" ADD COLUMN IF NOT EXISTS "TopicId" BIGINT NULL
    REFERENCES "Topics" ("TopicId") ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_comments_topic_id ON "Comments" ("TopicId");

COMMENT ON TABLE "Topics" IS
    'One row per (analysis run, channel, topic index) produced by '
    'TelegramParser.ChannelAudience''s TF-IDF+NMF topic model '
    '(topic_model_nmf_better() in that service''s app.py). Not a stable '
    'taxonomy - topic ids/keywords are re-fit on every /analyze run; see '
    'this migration''s header comment.';
COMMENT ON COLUMN "Comments"."TopicId" IS
    'Most recent TF-IDF/NMF topic assignment for this comment (see '
    '"Topics" table) - NULL until a TelegramParser.ChannelAudience '
    'analysis run has covered this comment''s channel, or for rows '
    'collected before this migration/that write-back existed. '
    'Overwritten by every later run that covers the same channel.';
