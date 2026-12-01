-- NOTE: for an EXISTING database, do not re-run this file - use
-- sql/migrations/0001_collection_provenance.sql instead. This file is
-- for a brand-new database only.

CREATE TABLE "CollectionRuns" (
    "CollectionId" UUID PRIMARY KEY,
    "ChannelUserName" TEXT NOT NULL,
    "Country" TEXT NOT NULL,
    "PostsRequested" INTEGER NOT NULL,
    "CommentsRequested" INTEGER NOT NULL,
    "StartedAtUtc" TIMESTAMPTZ NOT NULL,
    "FinishedAtUtc" TIMESTAMPTZ,
    "Status" TEXT NOT NULL DEFAULT 'running',
    "ErrorMessage" TEXT,
    "RawRowCount" INTEGER,
    "RawSha256" TEXT,
    "RawSha512" TEXT
);

CREATE INDEX idx_collectionruns_channel ON "CollectionRuns" ("ChannelUserName");
CREATE INDEX idx_collectionruns_started ON "CollectionRuns" ("StartedAtUtc");

-- Z3 TF-IDF/NMF keywords/topics (see migrations/0005_topics.sql for the
-- equivalent ALTER/CREATE against an existing database, and that file's
-- header comment for why topic ids are per-run, not a stable taxonomy).
-- Defined before "Comments" so that table's "TopicId" column can
-- reference it directly.
CREATE TABLE "Topics" (
    "TopicId" BIGSERIAL PRIMARY KEY,
    "AnalysisRunId" UUID NOT NULL,
    "ChannelUserName" TEXT NOT NULL,
    "TopicIndex" INTEGER NOT NULL,
    "Keywords" TEXT NOT NULL,
    "CreatedAtUtc" TIMESTAMPTZ NOT NULL
);

CREATE INDEX idx_topics_run_channel ON "Topics" ("AnalysisRunId", "ChannelUserName");

CREATE TABLE "Comments" (
    "Id" BIGSERIAL PRIMARY KEY,
    "ChannelUserName" TEXT NOT NULL,
    "PostId" INTEGER NOT NULL,
    "CommentId" INTEGER NOT NULL,
    "CommentDate" TIMESTAMPTZ NOT NULL,
    "CommentText" TEXT NOT NULL,
    "SenderId" BIGINT NOT NULL,
    "Country" TEXT NOT NULL,
    "CollectionId" UUID NULL REFERENCES "CollectionRuns" ("CollectionId"),
    -- Z3-LID-NORMALIZATION (see migrations/0003_language_normalization.sql
    -- for the equivalent ALTER TABLE against an existing database).
    "Language" TEXT NULL,
    "NormalizedText" TEXT NULL,
    "ThreadId" INTEGER NULL,
    -- Z3 TF-IDF/NMF (see migrations/0005_topics.sql).
    "TopicId" BIGINT NULL REFERENCES "Topics" ("TopicId") ON DELETE SET NULL,
    -- Z3-D31-SEARCH (see migrations/0004_search_index.sql for the
    -- equivalent ALTER TABLE against an existing database, and that
    -- file's header comment for why 'simple' config was chosen).
    "SearchVector" tsvector
        GENERATED ALWAYS AS (to_tsvector('simple', coalesce("NormalizedText", "CommentText", ''))) STORED
);

CREATE INDEX idx_comments_country_sender ON "Comments" ("Country", "SenderId");
CREATE INDEX idx_comments_sender ON "Comments" ("SenderId");
CREATE INDEX idx_comments_date ON "Comments" ("CommentDate");
CREATE INDEX idx_comments_collection_id ON "Comments" ("CollectionId");
CREATE INDEX idx_comments_language ON "Comments" ("Language");
CREATE INDEX idx_comments_thread_id ON "Comments" ("ThreadId");
CREATE INDEX idx_comments_topic_id ON "Comments" ("TopicId");
CREATE INDEX idx_comments_search_vector ON "Comments" USING GIN ("SearchVector");
CREATE INDEX idx_comments_channel ON "Comments" ("ChannelUserName");

CREATE TABLE "AuditLog" (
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

CREATE INDEX idx_auditlog_occurred ON "AuditLog" ("OccurredAtUtc");
CREATE INDEX idx_auditlog_operation ON "AuditLog" ("Operation");

CREATE TABLE "SenderCrossCountryStatistics" (
    "Id" BIGSERIAL PRIMARY KEY,
    "SenderId" BIGINT NOT NULL UNIQUE,
    "UaCommentsCount" INTEGER NOT NULL,
    "RuCommentsCount" INTEGER NOT NULL
);