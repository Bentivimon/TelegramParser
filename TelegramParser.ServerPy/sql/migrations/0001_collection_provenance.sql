-- Migration 0001: collection provenance (checklist Z1/WORM, Z1 chain-of-custody,
-- Z2 collection history).
--
-- NOT applied automatically and NOT run by anything in this repo. Apply it
-- yourself, against a backed-up database, before deploying code that reads
-- or writes Comments.CollectionId (raw_storage.py / telegram_management_service.py
-- as of this change) - running that code against a database that hasn't had
-- this migration applied will fail every insert with "column CollectionId
-- does not exist".
--
-- Safe against the existing ~249k+ production rows: CollectionId is added
-- as NULLable, so every pre-existing Comments row simply gets NULL,
-- meaning "collected before provenance tracking existed" - this is an
-- honest, explicit gap, not backfilled or guessed.
--
-- Apply with, e.g.:
--   docker exec -i telegram_parser_db psql -U postgres -d telegram \
--     < TelegramParser.ServerPy/sql/migrations/0001_collection_provenance.sql

CREATE TABLE IF NOT EXISTS "CollectionRuns" (
    "CollectionId" UUID PRIMARY KEY,
    "ChannelUserName" TEXT NOT NULL,
    "Country" TEXT NOT NULL,
    "PostsRequested" INTEGER NOT NULL,
    "CommentsRequested" INTEGER NOT NULL,
    "StartedAtUtc" TIMESTAMPTZ NOT NULL,
    "FinishedAtUtc" TIMESTAMPTZ,
    "Status" TEXT NOT NULL DEFAULT 'running',  -- running | success | error
    "ErrorMessage" TEXT,
    "RawRowCount" INTEGER,
    "RawSha256" TEXT,
    "RawSha512" TEXT
);

CREATE INDEX IF NOT EXISTS idx_collectionruns_channel ON "CollectionRuns" ("ChannelUserName");
CREATE INDEX IF NOT EXISTS idx_collectionruns_started ON "CollectionRuns" ("StartedAtUtc");

ALTER TABLE "Comments" ADD COLUMN IF NOT EXISTS "CollectionId" UUID NULL
    REFERENCES "CollectionRuns" ("CollectionId");

CREATE INDEX IF NOT EXISTS idx_comments_collection_id ON "Comments" ("CollectionId");

COMMENT ON COLUMN "Comments"."CollectionId" IS
    'NULL = collected before provenance tracking existed (pre-migration-0001 rows). '
    'Non-null = the CollectionRuns row that first inserted this comment; it is '
    'NOT updated on later re-collections that merely re-observe the same comment.';
