"""Z3 TF-IDF/NMF (checklist Z3's combined "keywords/topics" line -
LID/normalisation/thread_id are already covered by
sql/migrations/0003_language_normalization.sql; this closes the
remaining piece) - persists this service's per-run topic model
(topic_model_nmf_better() in app.py) back onto "Comments".

Requires sql/migrations/0005_topics.sql (new "Topics" table and
"Comments"."TopicId" column). Degrades gracefully if that migration has
not been applied yet: write_topic_assignments() catches the resulting DB
error, logs a warning, and returns 0 without raising - the rest of
run_analysis() (CSV/graph outputs, the provenance manifest) is
unaffected either way, the same convention used throughout this repo for
every other migration-gated column (see e.g.
TelegramParser.ServerPy/metadata_validation.py and the Language/
NormalizedText/ThreadId handling in the collection pipeline).

Design note: topic_model_nmf_better() fits ONE TF-IDF+NMF model across
the whole queried snapshot, not per channel - so within a single run,
every channel it covers gets the exact same topic_keywords list. Each
"Topics" row is still written scoped to one (AnalysisRunId,
ChannelUserName) pair (see migrations/0005_topics.sql's header for why):
that way a later run whose snapshot only covers some channels (e.g. a
filtered CSV input) only overwrites "Comments"."TopicId" for comments in
those channels, instead of leaving every other channel's comments
pointing at Topics rows with no corresponding update - and it keeps the
door open for a future per-channel model without changing the schema.
Topic ids/keywords are NOT a stable taxonomy across runs - see
Topic's docstring in TelegramParser.ServerPy/models.py.
"""
from __future__ import annotations

import logging

import pandas as pd
from sqlalchemy import text

logger = logging.getLogger(__name__)


def write_topic_assignments(engine, df: pd.DataFrame, topic_labels, topic_keywords,
                             analysis_run_id: str, created_utc_iso: str) -> int:
    """Writes one "Topics" row per (channel present in df, topic index)
    for this run, then points every comment in df at the row matching
    its own channel + assigned topic index. Returns the number of
    "Comments" rows updated (0 if migration 0005 is not applied, or if
    df is missing the "Id" column load_data_from_pg() is expected to
    include - both logged as a warning, never raised, so a missing
    write-back never fails the surrounding analysis run).

    df must have one row per label in topic_labels, in the same order
    (exactly what topic_model_nmf_better() returns for the df passed
    into it) and an "Id" column (Comments.Id).
    """
    if "Id" not in df.columns:
        logger.warning(
            "write_topic_assignments: df has no 'Id' column - skipping topic "
            "write-back (check load_data_from_pg()'s SELECT list)."
        )
        return 0
    if len(df) != len(topic_labels):
        logger.warning(
            "write_topic_assignments: len(df)=%d != len(topic_labels)=%d - "
            "skipping topic write-back, row alignment can't be trusted.",
            len(df), len(topic_labels),
        )
        return 0

    keywords_by_index = {i: kw for i, kw in enumerate(topic_keywords)}
    channels = sorted(df["ChannelUserName"].astype(str).unique())

    try:
        with engine.begin() as conn:
            topic_id_by_channel_index: dict[tuple[str, int], int] = {}
            for channel in channels:
                for topic_index, keywords in keywords_by_index.items():
                    result = conn.execute(
                        text(
                            'INSERT INTO "Topics" '
                            '("AnalysisRunId", "ChannelUserName", "TopicIndex", "Keywords", "CreatedAtUtc") '
                            'VALUES (:run_id, :channel, :topic_index, :keywords, :created_utc) '
                            'RETURNING "TopicId"'
                        ),
                        {
                            "run_id": analysis_run_id,
                            "channel": channel,
                            "topic_index": topic_index,
                            "keywords": keywords,
                            "created_utc": created_utc_iso,
                        },
                    )
                    topic_id_by_channel_index[(channel, topic_index)] = result.scalar_one()

            updates = []
            for comment_id, channel, topic_index in zip(
                df["Id"], df["ChannelUserName"].astype(str), pd.Series(list(topic_labels)).astype(int)
            ):
                topic_id = topic_id_by_channel_index.get((channel, int(topic_index)))
                if topic_id is not None:
                    updates.append({"id": int(comment_id), "topic_id": topic_id})

            if updates:
                conn.execute(
                    text('UPDATE "Comments" SET "TopicId" = :topic_id WHERE "Id" = :id'),
                    updates,
                )
            return len(updates)
    except Exception as exc:
        logger.warning(
            "write_topic_assignments: skipping topic write-back, most likely "
            "because migrations/0005_topics.sql has not been applied yet "
            "(%s: %s)",
            type(exc).__name__, exc,
        )
        return 0
