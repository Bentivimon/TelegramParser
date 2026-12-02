"""Z3 TF-IDF/NMF persistence - management-app side of the write-back.

Counterpart to TelegramParser.ChannelAudience/analytics_topics.py: that
module no longer touches Postgres at all. Under Z1-OFFLINE-DMZ, neither
analytics service (channel-audience-app, detection-app) has a network
route to `postgres` any more (see docker-compose.yml's analytics_net
split and docs/security_policy.md's "Offline-first / DMZ separation"),
so it only writes a topic_assignments.json file into its own output
folder instead (see that module's docstring for the history: it used to
write directly and the resulting OperationalError was being silently
swallowed and misreported as "migration not applied").

This module is what actually runs the INSERT INTO "Topics" / UPDATE
"Comments" SET "TopicId" ... that analytics_topics.py used to do itself,
using management-app's own Postgres connection - it sits on both
collection_net and analytics_net, so it's the one service that still
can. telegram_management_service.py's run_data_analysis_async() fetches
topic_assignments.json over HTTP from the analytics service's
/results/{filename} (after polling /results for done.txt) and calls
apply_topic_assignments() below with its own AsyncSession.

Degrades the same way the old code did: catches its own DB errors (e.g.
migrations/0005_topics.sql not applied yet), logs a warning, and returns
0 without raising - a missing write-back must never fail the surrounding
run_data_analysis_async() call.
"""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


async def apply_topic_assignments(session: AsyncSession, payload: dict) -> int:
    """payload is topic_assignments.json's parsed content, as written by
    ChannelAudience/Detection's analytics_topics.write_topic_assignments_file():
    {"analysis_run_id": str, "created_utc": iso str,
     "topics": [{"channel": str, "topic_index": int, "keywords": str}, ...],
     "assignments": [{"id": int, "channel": str, "topic_index": int}, ...]}

    Returns the number of "Comments" rows updated (0 if there are no
    assignments to apply, or on any DB error - e.g. migration 0005 not
    applied - logged as a warning, never raised).
    """
    topics = payload.get("topics") or []
    assignments = payload.get("assignments") or []
    analysis_run_id = payload.get("analysis_run_id")
    created_utc_raw = payload.get("created_utc")

    if not assignments:
        return 0

    # asyncpg (unlike psycopg2) binds a raw text()/positional-param query's
    # TIMESTAMPTZ argument by Python type, not by casting the string Postgres
    # would otherwise accept - it needs an actual datetime object, the same
    # reason AuditLogRepository.append() stores a datetime object rather
    # than its .isoformat() string (see audit_log.py's comment on that).
    try:
        created_utc = datetime.fromisoformat(created_utc_raw) if created_utc_raw else None
    except (TypeError, ValueError) as exc:
        logger.warning(
            "apply_topic_assignments: could not parse created_utc=%r (%s) - "
            "skipping topic write-back.",
            created_utc_raw, exc,
        )
        return 0

    try:
        topic_id_by_channel_index: dict[tuple[str, int], int] = {}
        for t in topics:
            result = await session.execute(
                text(
                    'INSERT INTO "Topics" '
                    '("AnalysisRunId", "ChannelUserName", "TopicIndex", "Keywords", "CreatedAtUtc") '
                    'VALUES (:run_id, :channel, :topic_index, :keywords, :created_utc) '
                    'RETURNING "TopicId"'
                ),
                {
                    "run_id": analysis_run_id,
                    "channel": t["channel"],
                    "topic_index": t["topic_index"],
                    "keywords": t["keywords"],
                    "created_utc": created_utc,
                },
            )
            topic_id_by_channel_index[(t["channel"], int(t["topic_index"]))] = result.scalar_one()

        updates = []
        for a in assignments:
            topic_id = topic_id_by_channel_index.get((a["channel"], int(a["topic_index"])))
            if topic_id is not None:
                updates.append({"id": int(a["id"]), "topic_id": topic_id})

        if updates:
            await session.execute(
                text('UPDATE "Comments" SET "TopicId" = :topic_id WHERE "Id" = :id'),
                updates,
            )
        await session.commit()
        return len(updates)
    except Exception as exc:
        await session.rollback()
        logger.warning(
            "apply_topic_assignments: skipping topic write-back, most likely "
            "because migrations/0005_topics.sql has not been applied yet "
            "(%s: %s)",
            type(exc).__name__, exc,
        )
        return 0
