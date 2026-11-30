from sqlalchemy.future import select
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from models import Comment, SenderCrossCountryStatistic, CollectionRun, AuditLogEntry
import audit_log
from typing import List

class CommentsRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(self, entity: Comment):
        self.session.add(entity)

    async def add_range(self, entities: list[Comment]):
        self.session.add_all(entities)

    async def get_all(self):
        result = await self.session.execute(select(Comment))
        return result.scalars().all()

    async def find(self, **kwargs):
        result = await self.session.execute(select(Comment).filter_by(**kwargs))
        return result.scalars().all()

    async def any(self, **kwargs):
        result = await self.session.execute(select(Comment).filter_by(**kwargs))
        return result.scalars().first() is not None

    async def get_by_sender(self, sender_id: int):
        stmt = select(Comment).where(Comment.SenderId == sender_id)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_by_post_comment_and_channel(self, channelUserName, postId, commentId):
        stmt = select(Comment).where(
            Comment.ChannelUserName == channelUserName,
            Comment.PostId == postId,
            Comment.CommentId == commentId
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_by_senders(self, sender_ids: List[int]):
        stmt = select(Comment).where(Comment.SenderId.in_(sender_ids))
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def search(self, text_query: str | None = None, country: str | None = None,
                      language: str | None = None, sender_id: int | None = None,
                      channel: str | None = None, date_from=None, date_to=None,
                      limit: int = 50, offset: int = 0):
        """Z3-D31-SEARCH. Returns (rows, mode) where rows is a list of
        (Comment, rank_or_None) tuples and mode is "indexed" (used
        Comments.SearchVector, requires sql/migrations/0004_search_index.sql)
        or "fallback" (SearchVector column missing - used a plain ILIKE scan
        over CommentText instead: slower, unranked, but still correct). This
        is the one DB-dependent code path in this project that is designed
        to degrade gracefully rather than fail outright if its migration is
        missing - see that migration file's header comment for why this one
        is different from migrations 0001/0003."""
        base_conditions = []
        if country:
            base_conditions.append(Comment.Country == country)
        if language:
            base_conditions.append(Comment.Language == language)
        if sender_id is not None:
            base_conditions.append(Comment.SenderId == sender_id)
        if channel:
            base_conditions.append(Comment.ChannelUserName == channel)
        if date_from is not None:
            base_conditions.append(Comment.CommentDate >= date_from)
        if date_to is not None:
            base_conditions.append(Comment.CommentDate <= date_to)

        if text_query:
            try:
                tsquery = func.websearch_to_tsquery("simple", text_query)
                rank = func.ts_rank(Comment.SearchVector, tsquery)
                stmt = (
                    select(Comment, rank.label("rank"))
                    .where(*base_conditions, Comment.SearchVector.op("@@")(tsquery))
                    .order_by(rank.desc())
                    .limit(limit)
                    .offset(offset)
                )
                result = await self.session.execute(stmt)
                rows = [(c, r) for c, r in result.all()]
                return rows, "indexed"
            except Exception:
                # Most likely cause: sql/migrations/0004_search_index.sql has
                # not been applied yet (Comments.SearchVector does not exist).
                # The failed statement aborts the current transaction in
                # Postgres - roll back before issuing the fallback query on
                # the same session, or it would fail too.
                await self.session.rollback()
                like_pattern = f"%{text_query}%"
                stmt = (
                    select(Comment)
                    .where(*base_conditions, Comment.CommentText.ilike(like_pattern))
                    .order_by(Comment.CommentDate.desc())
                    .limit(limit)
                    .offset(offset)
                )
                result = await self.session.execute(stmt)
                rows = [(c, None) for c in result.scalars().all()]
                return rows, "fallback"

        stmt = (
            select(Comment)
            .where(*base_conditions)
            .order_by(Comment.CommentDate.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        rows = [(c, None) for c in result.scalars().all()]
        # no free-text query was given - Comments.SearchVector was never
        # touched, so "indexed" would overstate what happened here.
        return rows, "metadata-only"

class CollectionRunsRepository:
    """Backs the Z1 chain-of-custody / Z2 collection-history requirement.
    Requires sql/migrations/0001_collection_provenance.sql to be applied."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def start(self, collection_id, channel_username, country, posts_requested,
                     comments_requested, started_at_utc):
        run = CollectionRun(
            CollectionId=collection_id,
            ChannelUserName=channel_username,
            Country=country,
            PostsRequested=posts_requested,
            CommentsRequested=comments_requested,
            StartedAtUtc=started_at_utc,
            Status="running",
        )
        self.session.add(run)
        await self.session.commit()
        return run

    async def finish(self, collection_id, status, finished_at_utc, error_message=None,
                      raw_row_count=None, raw_sha256=None, raw_sha512=None):
        result = await self.session.execute(
            select(CollectionRun).where(CollectionRun.CollectionId == collection_id)
        )
        run = result.scalars().first()
        if run is None:
            return None
        run.Status = status
        run.FinishedAtUtc = finished_at_utc
        run.ErrorMessage = error_message
        run.RawRowCount = raw_row_count
        run.RawSha256 = raw_sha256
        run.RawSha512 = raw_sha512
        await self.session.commit()
        return run


class AuditLogRepository:
    """Z1-AUDIT-ACCESS / P1-IB-AUDIT. Requires sql/migrations/0002_audit_log.sql.
    See audit_log.py for the hash-chain math (kept DB-free and unit-tested
    there); this class is only the thin persistence layer on top of it."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def _last_hash(self) -> str:
        stmt = select(AuditLogEntry.Hash).order_by(AuditLogEntry.Id.desc()).limit(1)
        result = await self.session.execute(stmt)
        row = result.scalars().first()
        return row or audit_log.GENESIS_HASH

    async def append(self, actor: str, operation: str, resource: str | None,
                      status: str, detail: str | None = None):
        # Hash over occurred_at.isoformat() of an actual datetime object (not
        # a pre-formatted string parsed separately by the DB driver), and we
        # store that SAME datetime object - so verify_chain(), which reloads
        # it from Postgres and calls .isoformat() on it again, reproduces an
        # identical string and therefore an identical hash. Mixing a hashed
        # string with a separately-parsed stored value here would make
        # verification spuriously fail on timestamps that were never touched.
        occurred_at_dt = audit_log.utcnow()
        occurred_at_iso = occurred_at_dt.isoformat()
        prev_hash = await self._last_hash()
        row_hash = audit_log.compute_hash(occurred_at_iso, actor, operation, resource, status, detail, prev_hash)
        entry = AuditLogEntry(
            OccurredAtUtc=occurred_at_dt,
            Actor=actor,
            Operation=operation,
            Resource=resource,
            Status=status,
            Detail=detail,
            PrevHash=prev_hash,
            Hash=row_hash,
        )
        self.session.add(entry)
        await self.session.commit()
        return entry

    async def verify_chain(self):
        stmt = select(AuditLogEntry).order_by(AuditLogEntry.Id.asc())
        result = await self.session.execute(stmt)
        rows = [
            {
                "Id": r.Id, "OccurredAtUtc": r.OccurredAtUtc if isinstance(r.OccurredAtUtc, str)
                    else r.OccurredAtUtc.isoformat(),
                "Actor": r.Actor, "Operation": r.Operation, "Resource": r.Resource,
                "Status": r.Status, "Detail": r.Detail, "PrevHash": r.PrevHash, "Hash": r.Hash,
            }
            for r in result.scalars().all()
        ]
        return audit_log.verify_chain_rows(rows)
