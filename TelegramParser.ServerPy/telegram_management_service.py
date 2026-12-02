import asyncio
import csv
import io
import os
import aiohttp
from telethon.tl.types import Channel, Message
from sqlalchemy import Column, BigInteger, Integer, Text, DateTime
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import declarative_base
from typing import List
import time
import datetime as dt
import raw_storage
import metadata_validation
import language_id
import text_normalize
import search_query
import export_catalog
import analytics_transfer
import analytics_topics_writeback
Base = declarative_base()

class CommentEntity(Base):
    __tablename__ = "Comments"

    Id = Column(BigInteger, primary_key=True, autoincrement=True)
    ChannelUserName = Column(Text, nullable=False)
    PostId = Column(Integer, nullable=False)
    CommentId = Column(Integer, nullable=False)
    CommentDate = Column(DateTime(timezone=True), nullable=False)
    CommentText = Column(Text, nullable=False)
    SenderId = Column(BigInteger, nullable=False)
    Country = Column(Text, nullable=False)
    # requires sql/migrations/0001_collection_provenance.sql - see raw_storage.py
    CollectionId = Column(UUID(as_uuid=True), nullable=True)
    # requires sql/migrations/0003_language_normalization.sql - see
    # language_id.py / text_normalize.py
    Language = Column(Text, nullable=True)
    NormalizedText = Column(Text, nullable=True)
    ThreadId = Column(Integer, nullable=True)

class TelegramManagementService:
    def __init__(self, unit_of_work, auth_service, statistics_queue, data_analysis_urls, logger):
        self._unit_of_work = unit_of_work
        self._auth_service = auth_service
        self._statistics_queue = statistics_queue
        self._data_analysis_urls = data_analysis_urls or []
        self._logger = logger

    async def audit(self, actor: str, operation: str, resource: str | None, status: str, detail: str | None = None):
        """Best-effort audit append - see audit_log.py / docs/security_policy.md.
        Never raises: a missing migration or a transient DB error must not
        turn an audit-logging call into a request failure."""
        try:
            await self._unit_of_work.audit_log.append(actor, operation, resource, status, detail)
        except Exception as ex:
            self._logger.error("AuditLog.append failed (migration 0002 applied?): %s", ex)

    async def get_sender_cross_country_statistics(self):
        entities = await self._unit_of_work.get_sender_cross_country_statistics()
        result = []
        for e in entities:
            result.append({
                "SenderId": e.SenderId,
                "UaCommentsCount": e.UaCommentsCount,
                "RuCommentsCount": e.RuCommentsCount
            })
        return result

    async def get_comments_by_sender(self, sender_id: int, country: str | None, order: str):
        query = await self._unit_of_work.comments.get_by_sender(sender_id)

        if country:
            query = [c for c in query if c.Country == country]

        reverse = (order.lower() == "desc")
        query.sort(key=lambda c: c.CommentDate, reverse=reverse)

        result = []
        for c in query:
            result.append({
                "ChannelUserName": c.ChannelUserName,
                "PostId": c.PostId,
                "CommentId": c.CommentId,
                "CommentDate": c.CommentDate.isoformat() if c.CommentDate else "",
                "CommentText": c.CommentText,
                "SenderId": c.SenderId,
                "Country": c.Country
            })
        return result

    async def get_comments_async(self, session_id, channel_username, posts_count, comments_count, country):
        client_model = self._auth_service.get_client_by_session_id(session_id)
        if not client_model:
            return ""

        client = client_model

        # resolve channel
        resolved = await client.get_entity(channel_username)
        if not isinstance(resolved, Channel):
            return ""

        channel = resolved

        # fetch posts
        posts = []
        async for msg in client.iter_messages(channel, limit=posts_count):
            if isinstance(msg, Message):
                posts.append(msg)
            await asyncio.sleep(0.5)  # flood wait protection

        # --- provenance: a real collection attempt is starting (checklist Z1
        # chain-of-custody / Z2 collection history). collection_id is fresh
        # per call, so raw_storage.write_raw_artifact() below can never clash
        # with a previous run's files.
        collection_id = raw_storage.new_collection_id()
        started_at = dt.datetime.now(dt.timezone.utc)
        try:
            await self._unit_of_work.collection_runs.start(
                collection_id, channel_username, country, posts_count, comments_count, started_at)
        except Exception as ex:
            # Most likely cause: sql/migrations/0001_collection_provenance.sql
            # has not been applied yet. Do not fail the whole collection over
            # a provenance-tracking problem - log it and continue without a
            # CollectionRuns row (CollectionId stays NULL on the rows below).
            self._logger.error("CollectionRuns.start failed (migration 0001 applied?): %s", ex)
            collection_id = None

        try:
            # collect comments
            entities, raw_rows = await self._collect_comment_entities(
                client, channel, posts, channel_username, comments_count, country, collection_id)

            raw_result = None
            if collection_id is not None:
                try:
                    raw_result = raw_storage.write_raw_artifact(
                        collection_id, channel_username, country, posts_count, comments_count, raw_rows)
                except raw_storage.RawStorageError as ex:
                    self._logger.error("Failed to write RAW artifact for %s: %s", collection_id, ex)

                # Z2-P2-METADATA: required-field validation against the
                # same raw_rows just written to RAW/WORM - see
                # metadata_validation.py / docs/metadata_registry.md.
                # Written into the same per-collection directory as the
                # RAW manifest, never blocking collection on a logging
                # failure.
                try:
                    validation_summary = metadata_validation.validate_rows(raw_rows)
                    metadata_validation.write_validation_manifest(
                        raw_storage.RAW_STORAGE_ROOT / collection_id, validation_summary, actor="telegram-collection")
                    if validation_summary.invalid_count > 0:
                        self._logger.warning(
                            "Collection %s: %d/%d rows failed required-field validation (see metadata_validation.json)",
                            collection_id, validation_summary.invalid_count, validation_summary.total)
                except Exception as ex:
                    self._logger.error("Metadata validation failed for %s: %s", collection_id, ex)

            if collection_id is not None:
                try:
                    await self._unit_of_work.collection_runs.finish(
                        collection_id, "success", dt.datetime.now(dt.timezone.utc),
                        raw_row_count=raw_result.row_count if raw_result else None,
                        raw_sha256=raw_result.sha256 if raw_result else None,
                        raw_sha512=raw_result.sha512 if raw_result else None)
                except Exception as ex:
                    self._logger.error("CollectionRuns.finish failed for %s: %s", collection_id, ex)
        except Exception:
            if collection_id is not None:
                try:
                    await self._unit_of_work.collection_runs.finish(
                        collection_id, "error", dt.datetime.now(dt.timezone.utc),
                        error_message="collection failed - see application logs")
                except Exception as ex:
                    self._logger.error("CollectionRuns.finish (error path) failed for %s: %s", collection_id, ex)
            raise

        # enqueue statistics update
        await self._statistics_queue.queue_update_async()

        # build CSV
        return self._generate_csv_from_entities(entities)

    async def _collect_comment_entities(self, client, channel, posts, channel_username, comments_count, country,
                                         collection_id=None):
        entities = []
        raw_rows = []
        for msg in posts:
            if msg.replies and msg.replies.replies > 0:
                start = time.perf_counter()
                async for reply in client.iter_messages(channel, reply_to=msg.id, limit=comments_count):
                    comment_date = getattr(reply, "date", None)
                    comment_text = (reply.message or "").replace("\r", " ").replace("\n", " ")
                    # RAW: every reply actually observed from Telegram this run,
                    # independent of whether it turns out to be a duplicate -
                    # this is the pre-dedup layer the checklist's WORM/hashing
                    # requirement is about (see raw_storage.py).
                    raw_rows.append({
                        "ChannelUserName": channel_username,
                        "PostId": msg.id,
                        "CommentId": reply.id,
                        "CommentDate": comment_date.isoformat() if comment_date else "",
                        "CommentText": comment_text,
                        "SenderId": reply.sender_id or -1,
                        "Country": country,
                        "ObservedAtUtc": dt.datetime.now(dt.timezone.utc).isoformat(),
                    })
                    existed = await self._unit_of_work.comments.get_by_post_comment_and_channel(channel_username,
                                                                                                msg.id, reply.id)
                    if not existed:
                        comment = {
                            "ChannelUserName": channel_username,
                            "PostId": msg.id,
                            "CommentId": reply.id,
                            "CommentDate": comment_date.isoformat() if comment_date else "",
                            "CommentText": comment_text,
                            "SenderId": reply.sender_id or -1,
                            "Country": country
                        }
                        entities.append(comment)
                        # Z3-LID-NORMALIZATION: computed once, at first ingestion,
                        # same "set only when newly created" policy as CollectionId
                        # above - re-observing an existing comment never overwrites
                        # its stored Language/NormalizedText/ThreadId.
                        lang_result = language_id.detect_language(comment_text)
                        normalized_text = text_normalize.normalize_text(comment_text)
                        thread_id = self._thread_id_for(reply, msg)
                        entity = CommentEntity(
                            ChannelUserName=channel_username,
                            PostId=msg.id,
                            CommentId=reply.id,
                            CommentDate=comment_date,
                            CommentText=comment_text,
                            SenderId=reply.sender_id or -1,
                            Country=country,
                            # a row's CollectionId reflects when it was FIRST
                            # ingested - a later re-collection that merely
                            # re-observes an existing comment does not touch it
                            CollectionId=collection_id,
                            Language=lang_result.code,
                            NormalizedText=normalized_text,
                            ThreadId=thread_id
                        )
                        await self._unit_of_work.comments.add(entity)
                    else:
                        entities.append({
                            "ChannelUserName": existed.ChannelUserName,
                            "PostId": existed.PostId,
                            "CommentId": existed.CommentId,
                            "CommentDate": existed.CommentDate.isoformat() if existed.CommentDate else "",
                            "CommentText": existed.CommentText,
                            "SenderId": existed.SenderId,
                            "Country": existed.Country
                        })
                    await asyncio.sleep(0.5)
                end = time.perf_counter()  # кінець заміру
                duration_ms = (end - start) * 1000
                self._logger.info(f"Отримання + обробка одного коментаря зайняла {duration_ms:.2f} мс")
        await self._unit_of_work.save_changes()
        return entities, raw_rows

    @staticmethod
    def _thread_id_for(reply, msg):
        """Z3-LID-NORMALIZATION "thread_id": best-effort grouping of a reply
        into the discussion thread it belongs to. Telethon exposes
        reply.reply_to.reply_to_top_id for a reply-to-a-reply (the root of
        the thread); a reply directly to the channel post itself has no
        reply_to_top_id, so the post's own id (msg.id) is the thread root.
        Defensive by design: this depends on telethon's object shape, which
        is not something this codebase controls, so any missing/unexpected
        attribute falls back to msg.id rather than raising - a best-effort
        grouping key, not a guaranteed-correct one. Not independently unit
        tested (it needs a live Telethon reply object); see language_id.py/
        text_normalize.py for the parts of this requirement that are."""
        try:
            reply_to = getattr(reply, "reply_to", None)
            top_id = getattr(reply_to, "reply_to_top_id", None) if reply_to else None
            return top_id or msg.id
        except Exception:
            return msg.id

    def _generate_csv_from_entities(self, entities):
        output = io.StringIO()
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(["ChannelUserName", "PostId", "CommentId", "CommentDate", "CommentText", "SenderId","Country"])
        for e in entities:
            writer.writerow([
                e["ChannelUserName"],
                e["PostId"],
                e["CommentId"],
                e["CommentDate"],
                e["CommentText"],
                e["SenderId"],
                e["Country"]
            ])
        return output.getvalue()

    async def run_update_sender_cross_country_statistics_async(self):
        await self._unit_of_work.execute_update_sender_cross_country_statistics()

    async def run_data_analysis_async(self):
        if not self._data_analysis_urls:
            self._logger.warning("No data analysis URLs configured.")
            return

        # Z1-OFFLINE-DMZ: write one encrypted transfer snapshot of
        # "Comments" and hand every analytics URL the same input_path,
        # instead of letting each analytics service query Postgres
        # directly over the network (see analytics_transfer.py's module
        # docstring and docs/security_policy.md's "Offline-first / DMZ
        # separation"). This is a hard requirement, not a
        # degrade-gracefully-if-missing one: with docker-compose.yml's
        # analytics_net split, the analytics services have no route to
        # postgres at all any more, so silently falling back to the old
        # "POST with no input_path" behaviour here would just make them
        # fail instead - see that module's write_snapshot() docstring for
        # why this is treated like the other required secrets
        # (MANAGEMENT_API_KEY, ANALYTICS_API_TOKEN) rather than like a
        # not-yet-applied migration.
        try:
            comments = await self._unit_of_work.comments.get_all()
            manifest = analytics_transfer.write_snapshot(comments, actor="management-app-trigger")
            transfer_path = str(analytics_transfer.TRANSFER_ROOT / manifest["data_file"])
        except Exception as ex:
            self._logger.error(
                "Failed to build the Z1-OFFLINE-DMZ analytics transfer snapshot "
                "(check ANALYTICS_TRANSFER_KEY) - skipping this analysis trigger "
                "entirely rather than falling back to direct DB access from the "
                "analytics services: %s", ex,
            )
            return

        async with aiohttp.ClientSession() as session:
            # Z1-SECRETS: found hardcoded during the Z1-CHAIN-OF-CUSTODY/
            # Z1-AUDIT-ACCESS pass over the analytics services - this was
            # missed in the original app.py-only Z1-SECRETS sweep. Same
            # value, now read from the environment like everywhere else
            # (see .env.example / docker-compose.yml).
            headers = {"ApiToken": os.environ["ANALYTICS_API_TOKEN"]}
            for url in self._data_analysis_urls:
                if not url.strip():
                    continue
                base_url = url.rstrip("/")
                try:
                    analyze_url = f"{base_url}/analyze"
                    params = {"input_path": transfer_path}
                    async with session.post(analyze_url, params=params, json={}, headers=headers) as resp:
                        if resp.status != 200:
                            self._logger.warning("Data analysis POST to %s returned %s", analyze_url, resp.status)
                            continue
                        self._logger.info("Data analysis POST to %s succeeded.", analyze_url)
                except Exception as ex:
                    self._logger.error("Failed to POST data analysis request to %s: %s", url, ex)
                    continue

                # Z3-TOPIC-WRITEBACK: /analyze only queues run_analysis() as
                # a FastAPI BackgroundTask, so the 200 above means "accepted",
                # not "finished" - poll /results for done.txt/error.log
                # before trying to fetch topic_assignments.json (written by
                # that service's analytics_topics.py - see its module
                # docstring for why it no longer writes to Postgres itself).
                # Known limitation: /results always serves the *latest*
                # output folder on the analytics service, so this assumes no
                # other /analyze call lands on the same service while this
                # poll is in flight - fine for this project's one-trigger-
                # at-a-time usage, not safe for concurrent triggers.
                await self._apply_topic_writeback(session, base_url, headers)

    async def _apply_topic_writeback(self, session, base_url: str, headers: dict,
                                      max_wait_seconds: int = 120, poll_interval: int = 2) -> None:
        max_tries = max_wait_seconds // poll_interval
        files = []
        for attempt in range(max_tries + 1):
            try:
                async with session.get(f"{base_url}/results", headers=headers) as resp:
                    if resp.status != 200:
                        self._logger.warning(
                            "Topic write-back: GET %s/results returned %s", base_url, resp.status)
                        return
                    status_payload = await resp.json(content_type=None)
            except Exception as ex:
                # A heavy /analyze run (CPU-bound NMF/rules work in a
                # FastAPI BackgroundTask) can make the analytics service
                # briefly unresponsive to new connections - treat that the
                # same as "not finished yet" and keep polling, rather than
                # giving up on the first transient reset/timeout.
                if attempt == max_tries:
                    self._logger.error(
                        "Topic write-back: failed to poll %s/results after %d attempt(s): %s",
                        base_url, attempt + 1, ex)
                    return
                self._logger.warning(
                    "Topic write-back: %s/results unreachable (%s), retrying: %s",
                    base_url, type(ex).__name__, ex)
                await asyncio.sleep(poll_interval)
                continue

            files = status_payload.get("files") or []
            if "error.log" in files:
                self._logger.warning(
                    "Topic write-back: %s's latest analysis run failed (error.log present) - skipping.",
                    base_url)
                return
            if "done.txt" in files:
                break
            if attempt == max_tries:
                self._logger.warning(
                    "Topic write-back: %s's analysis did not finish within %ss - skipping.",
                    base_url, max_wait_seconds)
                return
            await asyncio.sleep(poll_interval)

        if "topic_assignments.json" not in files:
            self._logger.info(
                "Topic write-back: %s's run wrote no topic_assignments.json "
                "(likely skipped - see that service's own logs) - nothing to apply.",
                base_url)
            return

        try:
            async with session.get(f"{base_url}/results/topic_assignments.json", headers=headers) as resp:
                if resp.status != 200:
                    self._logger.warning(
                        "Topic write-back: fetching topic_assignments.json from %s returned %s",
                        base_url, resp.status)
                    return
                assignments_payload = await resp.json(content_type=None)
        except Exception as ex:
            self._logger.error(
                "Topic write-back: failed to fetch topic_assignments.json from %s: %s", base_url, ex)
            return

        try:
            applied = await analytics_topics_writeback.apply_topic_assignments(
                self._unit_of_work.session, assignments_payload)
            self._logger.info(
                "Topic write-back: applied %d TopicId update(s) from %s.", applied, base_url)
        except Exception as ex:
            self._logger.error(
                "Topic write-back: failed to apply topic assignments from %s: %s", base_url, ex)

    async def get_comments_for_senders(self, sender_ids: List[int], country: str):
        # базовий запит
        query = await self._unit_of_work.comments.get_by_senders(sender_ids)

        # фільтрація по країні
        if country and country.upper() in ("UK", "RU"):
            query = [c for c in query if c.Country == country.upper()]
        # якщо country == "Both" або пусто — не фільтруємо

        # формуємо результат
        result = []
        for c in query:
            result.append({
                "ChannelUserName": c.ChannelUserName,
                "PostId": c.PostId,
                "CommentId": c.CommentId,
                "CommentDate": c.CommentDate.isoformat() if c.CommentDate else "",
                "CommentText": c.CommentText,
                "SenderId": c.SenderId,
                "Country": c.Country
            })
        return result

    async def search_comments(self, text_query, country, language, sender_id, channel,
                               date_from, date_to, limit, offset):
        """Z3-D31-SEARCH. Returns (results, mode) - see
        CommentsRepository.search() for what "mode" means (indexed vs
        fallback vs metadata-only). text_query is sanitized here, not left
        to the caller, so every caller (API endpoint, future callers) gets
        the same length cap / control-character stripping for free."""
        sanitized_query = search_query.sanitize_query(text_query)
        rows, mode = await self._unit_of_work.comments.search(
            text_query=sanitized_query or None,
            country=country,
            language=language,
            sender_id=sender_id,
            channel=channel,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            offset=offset,
        )
        results = []
        for comment, rank in rows:
            results.append({
                "ChannelUserName": comment.ChannelUserName,
                "PostId": comment.PostId,
                "CommentId": comment.CommentId,
                "CommentDate": comment.CommentDate.isoformat() if comment.CommentDate else "",
                "CommentText": comment.CommentText,
                "NormalizedText": comment.NormalizedText,
                "SenderId": comment.SenderId,
                "Country": comment.Country,
                "Language": comment.Language,
                "ThreadId": comment.ThreadId,
                "Rank": float(rank) if rank is not None else None,
            })
        return results, mode

    async def export_search_results(self, text_query, country, language, sender_id, channel,
                                     date_from, date_to, fmt, max_rows, actor="api-key"):
        """Z3-D31-SEARCH "controlled export ... with a manifest". Runs the
        same search as search_comments() (capped at max_rows, no pagination
        - this is a one-shot export, not a paged UI query) and writes the
        result set through export_catalog.py's WORM-style
        write_export_artifact(), so the export can later be proven to be
        exactly what was produced for these filters."""
        results, mode = await self.search_comments(
            text_query, country, language, sender_id, channel, date_from, date_to,
            limit=max_rows, offset=0)

        fieldnames = ["ChannelUserName", "PostId", "CommentId", "CommentDate", "CommentText",
                      "NormalizedText", "SenderId", "Country", "Language", "ThreadId"]
        filters = {
            "q": text_query or None,
            "country": country,
            "language": language,
            "sender_id": sender_id,
            "channel": channel,
            "date_from": date_from.isoformat() if date_from else None,
            "date_to": date_to.isoformat() if date_to else None,
            "mode": mode,
        }
        export_id = export_catalog.new_export_id()
        write_result = export_catalog.write_export_artifact(
            export_id, fmt, results, fieldnames, filters, actor=actor)
        return write_result, mode