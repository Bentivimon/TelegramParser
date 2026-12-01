"""D31-INTEGRATION

Full pipeline: ingest -> RAW/WORM -> hash/provenance -> normalise -> index
-> query -> controlled export.

This is a REAL, automated version of the manual end-to-end verification
run against the production database on 2026-11-30 (see
STAGE_1_RESULTS.md) - but it needs a live Postgres reachable with the
usual POSTGRES_HOST/PORT/USER/PASSWORD/DB env vars (db.py's defaults
point at localhost:5432; the docker-compose stack publishes Postgres on
5433 - see docker-compose.yml), with every migration under sql/migrations/
already applied. If no such database is reachable, this test SKIPS
itself with a clear reason rather than failing or silently passing -
`pytest tests/` must still stay green with no Docker stack up (same
reasoning as every other skip-stub in this directory), but this file
earns that green by actually checking connectivity, not by assuming it.

What this test exercises, step by step, mirroring
sandbox/demo_pipeline/run_demo.py's DB-free steps plus the parts that
genuinely need Postgres (which run_demo.py explicitly does NOT cover -
see its own module docstring):

1. Generate synthetic comments (sandbox/synthetic_data/generate.py) -
   fabricated text/channel/sender, never real Telegram data.
2. RAW/WORM: raw_storage.write_raw_artifact() + verify_manifest()
   (written under tmp_path, not the real ./raw_storage).
3. Hash/provenance: CollectionRunsRepository.start()/finish(), recording
   the manifest's own sha256/sha512 - the chain-of-custody link between
   a CollectionRuns row and its RAW artifact.
4. Normalise: language_id.detect_language() + text_normalize.normalize_text()
   per row.
5. Ingest into the live `Comments` table (CommentsRepository.add_range()),
   tagged with this run's CollectionId and a throwaway, obviously-fake
   ChannelUserName (see FAKE_TEST_CHANNEL_PREFIX below) so it can never
   be confused with real collected data and is trivially found for
   cleanup.
6. Index + query: CommentsRepository.search() for a word taken directly
   from one of this run's own generated comments - asserts mode ==
   "indexed" (proving sql/migrations/0004_search_index.sql's
   Comments.SearchVector/GIN index is actually in place and actually
   used, not silently falling back to the unranked ILIKE scan) and that
   the expected row comes back.
7. Controlled export: export_catalog.write_export_artifact() over the
   search results + verify_export_manifest() (written under tmp_path,
   not the real ./export_catalog).
8. Read-only sanity check: AuditLogRepository.verify_chain() against
   whatever is currently in the live AuditLog table. Deliberately
   READ-ONLY - this test does not append to AuditLog itself, because
   AuditLog is an append-only hash chain (see audit_log.py): a test that
   writes rows to it on every run would permanently grow the real
   production audit trail, and deleting them afterwards during cleanup
   would break the very tamper-evidence guarantee the whole project is
   built around. Comments/CollectionRuns rows this test inserts, by
   contrast, are ordinary mutable data it is safe to delete again, and
   it does so in a `finally` block.

What this deliberately does NOT cover: an actual live Telegram
collection (QR login, Telethon/MTProto) - automating that against a real
account from a test suite would be both unsafe and not reproducible, so
"ingest" here means inserting already-fetched (fabricated) rows, not
driving telegram_service.py/auth_manager.py. That gap is the same one
tests/test_collection.py's skip-stub already documents.
"""
from __future__ import annotations

import asyncio
import re

import pytest

import export_catalog
import language_id
import raw_storage
import text_normalize
from db import async_session, engine
from generate import generate_synthetic_comment_dicts
from models import Comment, CollectionRun
from repositories import AuditLogRepository, CollectionRunsRepository, CommentsRepository
from sqlalchemy import delete, text as sa_text

FAKE_TEST_CHANNEL_PREFIX = "d31_integration_test_"
_WORD_RE = re.compile(r"\w{4,}", re.UNICODE)


async def _db_is_reachable() -> bool:
    try:
        async with async_session() as session:
            await session.execute(sa_text("SELECT 1"))
        return True
    except Exception:
        return False


def _run(coro):
    """Runs coro in its own fresh event loop, then disposes db.py's
    module-level async engine (closing its pooled asyncpg connections)
    before returning.

    This function is called several times in this file (_db_is_reachable(),
    _run_db_steps(), _cleanup()), each via its own asyncio.run() - i.e. each
    on a brand-new event loop. db.py's `engine`/`async_session` are created
    ONCE at import time and shared by the real app too (where a single
    uvicorn event loop lives for the whole process, so this never bites in
    production). Without disposing here, the pool can hand a later call a
    connection whose asyncpg transport is still bound to a *previous*,
    already-closed event loop - on Windows (ProactorEventLoop) this surfaces
    as a hard crash (AttributeError: 'NoneType' object has no attribute
    'send' -> RuntimeError: Event loop is closed -> asyncpg.exceptions.
    InterfaceError: cannot perform operation: another operation is in
    progress); disposing after every run forces a fresh connection, bound to
    whichever loop is current, next time.
    """
    async def _wrapped():
        try:
            return await coro
        finally:
            await engine.dispose()

    return asyncio.run(_wrapped())


def _pick_search_word(rows: list[dict]) -> str | None:
    """Finds a word (>=4 word-characters) from the first non-empty
    CommentText among the generated rows, to use as a search query that
    is guaranteed to match something this test itself inserted."""
    for row in rows:
        text_value = row.get("CommentText") or ""
        match = _WORD_RE.search(text_value)
        if match:
            return match.group(0).lower()
    return None


@pytest.fixture(autouse=True)
def _redirect_worm_roots(tmp_path, monkeypatch):
    """Every WORM-style write in this test goes under tmp_path, never
    the real ./raw_storage or ./export_catalog - same technique
    sandbox/demo_pipeline/run_demo.py uses, for the same reason."""
    monkeypatch.setattr(raw_storage, "RAW_STORAGE_ROOT", tmp_path / "raw_storage")
    monkeypatch.setattr(export_catalog, "EXPORT_CATALOG_ROOT", tmp_path / "export_catalog")


def test_full_pipeline_against_a_live_database():
    if not _run(_db_is_reachable()):
        pytest.skip(
            "no live Postgres reachable (checked SELECT 1 via db.py's "
            "connection settings) - start the docker-compose stack and/or "
            "set POSTGRES_HOST/PORT/USER/PASSWORD/DB, with every "
            "sql/migrations/*.sql applied, to run this test"
        )

    test_channel = f"{FAKE_TEST_CHANNEL_PREFIX}{raw_storage.new_collection_id()}"

    # ---- [1] generate synthetic comments ----
    rows = generate_synthetic_comment_dicts(10, seed=42)
    search_word = _pick_search_word(rows)
    assert search_word is not None, "fixture bug: no row had any text to search for"

    # ---- [2] RAW/WORM ----
    collection_id = raw_storage.new_collection_id()
    raw_rows = [{k: v for k, v in r.items() if k != "expected_language"} for r in rows]
    write_result = raw_storage.write_raw_artifact(
        collection_id, test_channel, "UK", posts_requested=50,
        comments_requested=len(rows), raw_rows=raw_rows)
    manifest_verify = raw_storage.verify_manifest(collection_id)
    assert manifest_verify.ok, f"RAW manifest failed to re-verify: {manifest_verify.reason}"

    # ---- [4] normalise (done before insert, so the DB rows already carry it) ----
    enriched = []
    for r in rows:
        lang = language_id.detect_language(r["CommentText"])
        normalized = text_normalize.normalize_text(r["CommentText"])
        enriched.append({**r, "DetectedLanguage": lang.code, "NormalizedText": normalized})

    async def _run_db_steps():
        async with async_session() as session:
            comments_repo = CommentsRepository(session)
            runs_repo = CollectionRunsRepository(session)
            audit_repo = AuditLogRepository(session)

            # ---- [3] hash/provenance ----
            import datetime as _dt
            started_at = _dt.datetime.now(_dt.timezone.utc)
            await runs_repo.start(collection_id, test_channel, "UK", 50, len(rows), started_at)
            await runs_repo.finish(
                collection_id, "success", _dt.datetime.now(_dt.timezone.utc),
                raw_row_count=write_result.row_count,
                raw_sha256=write_result.sha256, raw_sha512=write_result.sha512,
            )

            # ---- [5] ingest into Comments ----
            comment_entities = [
                Comment(
                    ChannelUserName=test_channel,
                    PostId=r["PostId"],
                    CommentId=r["CommentId"],
                    CommentDate=_dt.datetime.now(_dt.timezone.utc),
                    CommentText=r["CommentText"] or "",
                    SenderId=r["SenderId"],
                    Country=r["Country"],
                    CollectionId=collection_id,
                    Language=r["DetectedLanguage"],
                    NormalizedText=r["NormalizedText"],
                )
                for r in enriched
            ]
            await comments_repo.add_range(comment_entities)
            await session.commit()

            # ---- [6] index + query ----
            search_rows, mode = await comments_repo.search(
                text_query=search_word, channel=test_channel, limit=50)

            # ---- [8] read-only audit-chain sanity check ----
            violations = await audit_repo.verify_chain()

            return search_rows, mode, violations

    try:
        search_rows, mode, violations = _run(_run_db_steps())

        assert mode == "indexed", (
            f"expected the GIN-indexed search path (sql/migrations/0004_search_index.sql "
            f"applied), got {mode!r} instead - Comments.SearchVector may be missing"
        )
        assert len(search_rows) >= 1, (
            f"search for {search_word!r} in channel {test_channel!r} found nothing, "
            f"even though this test just inserted a row containing it"
        )
        found_texts = {c.CommentText for c, _rank in search_rows}
        assert any(search_word in t.lower() for t in found_texts)

        assert violations == [], (
            f"live AuditLog hash chain has {len(violations)} violation(s) - "
            f"unrelated to this test's own data (read-only check), but a real "
            f"finding if non-empty: {violations}"
        )

        # ---- [7] controlled export ----
        export_id = export_catalog.new_export_id()
        export_fieldnames = ["ChannelUserName", "PostId", "CommentId", "CommentText",
                              "SenderId", "Country"]
        export_rows = [
            {
                "ChannelUserName": c.ChannelUserName, "PostId": c.PostId,
                "CommentId": c.CommentId, "CommentText": c.CommentText,
                "SenderId": c.SenderId, "Country": c.Country,
            }
            for c, _rank in search_rows
        ]
        export_result = export_catalog.write_export_artifact(
            export_id, "csv", export_rows, export_fieldnames,
            filters={"test": "D31-INTEGRATION", "channel": test_channel},
            actor="test_end_to_end",
        )
        export_verify = export_catalog.verify_export_manifest(export_id)
        assert export_verify.ok, f"export manifest failed to re-verify: {export_verify.reason}"
        assert export_result.row_count == len(export_rows)

    finally:
        # Comments/CollectionRuns are ordinary mutable rows (unlike
        # AuditLog) - safe, and necessary, to clean up after a test that
        # inserted fabricated data into a real database.
        async def _cleanup():
            async with async_session() as session:
                await session.execute(delete(Comment).where(Comment.ChannelUserName == test_channel))
                await session.execute(delete(CollectionRun).where(CollectionRun.CollectionId == collection_id))
                await session.commit()

        _run(_cleanup())
