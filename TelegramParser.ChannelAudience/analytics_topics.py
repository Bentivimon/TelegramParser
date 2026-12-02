"""Z3 TF-IDF/NMF (checklist Z3's combined "keywords/topics" line -
LID/normalisation/thread_id are already covered by
sql/migrations/0003_language_normalization.sql; this closes the
remaining piece) - writes this service's per-run topic model
(topic_model_nmf_better() in app.py) out as a results FILE, for
management-app to apply back onto "Comments"/"Topics".

Z1-OFFLINE-DMZ history: this module used to open its OWN direct Postgres
connection here (engine = create_engine(...), same as load_data_from_pg())
and write "Topics"/"Comments"."TopicId" itself. That stopped working the
moment docker-compose.yml's analytics_net split landed: this service has
no network route to `postgres` any more (see docs/security_policy.md's
"Offline-first / DMZ separation"), so every call failed with
psycopg2.OperationalError: could not translate host name "postgres" ...
- and the try/except around it silently swallowed that, logging a
misleading "most likely migration not applied" warning instead of the
real cause (confirmed live: with migrations/0005_topics.sql actually
applied and 250k+ real rows analyzed, "Comments"."TopicId" stayed NULL
for all of them because this call never reached Postgres at all).

Fixed by moving the actual Postgres write to management-app, which still
has a route to `postgres` (it sits on both collection_net and
analytics_net - see docker-compose.yml). This module now only serializes
the per-run topic assignments to <folder>/topic_assignments.json,
alongside this run's other output files (channel_overlaps.csv,
topics_better.csv, ...) - covered by the existing /results and
/results/{filename} endpoints the same way they are, no new endpoint
needed. management-app fetches that file over HTTP after polling for
completion and does the INSERT/UPDATE itself - see
TelegramParser.ServerPy/analytics_topics_writeback.py and
telegram_management_service.py's run_data_analysis_async().

Design note (unchanged from before this fix): topic_model_nmf_better()
fits ONE TF-IDF+NMF model across the whole queried snapshot, not per
channel - so within a single run, every channel it covers gets the exact
same topic_keywords list. Each "Topics" row is still written scoped to
one (AnalysisRunId, ChannelUserName) pair (see
migrations/0005_topics.sql's header for why): that way a later run whose
snapshot only covers some channels (e.g. a filtered CSV input) only
overwrites "Comments"."TopicId" for comments in those channels, instead
of leaving every other channel's comments pointing at Topics rows with
no corresponding update - and it keeps the door open for a future
per-channel model without changing the schema. Topic ids/keywords are
NOT a stable taxonomy across runs - see Topic's docstring in
TelegramParser.ServerPy/models.py.
"""
from __future__ import annotations

import json
import logging
import os

import pandas as pd

logger = logging.getLogger(__name__)

ASSIGNMENTS_FILENAME = "topic_assignments.json"


def write_topic_assignments_file(folder: str, df: pd.DataFrame, topic_labels, topic_keywords,
                                  analysis_run_id: str, created_utc_iso: str) -> int:
    """Writes <folder>/topic_assignments.json: one "topics" entry per
    (channel present in df, topic index) for this run, and one
    "assignments" entry per comment pointing at its own channel + assigned
    topic index - everything management-app's apply_topic_assignments()
    needs to reproduce the old direct-write behaviour without this
    service touching Postgres itself.

    Returns the number of assignment rows written (0 if df is missing the
    "Id" column the transfer snapshot/load_data_from_pg() is expected to
    include, or if df/topic_labels don't line up - both logged as a
    warning, never raised, so a missing write-back never fails the
    surrounding analysis run; also 0, logged as a warning, if the file
    itself can't be written).

    df must have one row per label in topic_labels, in the same order
    (exactly what topic_model_nmf_better() returns for the df passed into
    it) and an "Id" column (Comments.Id).
    """
    if "Id" not in df.columns:
        logger.warning(
            "write_topic_assignments_file: df has no 'Id' column - skipping "
            "topic write-back (check load_data()'s input)."
        )
        return 0
    if len(df) != len(topic_labels):
        logger.warning(
            "write_topic_assignments_file: len(df)=%d != len(topic_labels)=%d - "
            "skipping topic write-back, row alignment can't be trusted.",
            len(df), len(topic_labels),
        )
        return 0

    keywords_by_index = {i: kw for i, kw in enumerate(topic_keywords)}
    channels = sorted(df["ChannelUserName"].astype(str).unique())

    topics = [
        {"channel": channel, "topic_index": topic_index, "keywords": keywords}
        for channel in channels
        for topic_index, keywords in keywords_by_index.items()
    ]
    assignments = [
        {"id": int(comment_id), "channel": channel, "topic_index": int(topic_index)}
        for comment_id, channel, topic_index in zip(
            df["Id"], df["ChannelUserName"].astype(str), pd.Series(list(topic_labels)).astype(int)
        )
    ]

    payload = {
        "schema_version": 1,
        "analysis_run_id": analysis_run_id,
        "created_utc": created_utc_iso,
        "topics": topics,
        "assignments": assignments,
    }
    try:
        with open(os.path.join(folder, ASSIGNMENTS_FILENAME), "w", encoding="utf-8") as f:
            json.dump(payload, f)
    except Exception as exc:
        logger.warning(
            "write_topic_assignments_file: failed to write %s (%s: %s) - "
            "skipping topic write-back.",
            ASSIGNMENTS_FILENAME, type(exc).__name__, exc,
        )
        return 0

    return len(assignments)
