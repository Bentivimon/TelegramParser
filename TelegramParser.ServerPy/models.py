from sqlalchemy import Column, Integer, BigInteger, Text, DateTime, Index, UniqueConstraint, Computed
from sqlalchemy.dialects.postgresql import UUID, TSVECTOR
from sqlalchemy.ext.declarative import declarative_base

Base = declarative_base()

class Comment(Base):
    __tablename__ = "Comments"

    Id = Column(BigInteger, primary_key=True, autoincrement=True)
    ChannelUserName = Column(Text, nullable=False)
    PostId = Column(Integer, nullable=False)
    CommentId = Column(Integer, nullable=False)
    CommentDate = Column(DateTime(timezone=True), nullable=False)
    CommentText = Column(Text, nullable=False)
    SenderId = Column(BigInteger, nullable=False)
    Country = Column(Text, nullable=False)
    # NULL = collected before provenance tracking existed (pre-migration-0001).
    # Requires sql/migrations/0001_collection_provenance.sql to be applied -
    # see that file before deploying code that sets this column.
    CollectionId = Column(UUID(as_uuid=True), nullable=True)
    # Z3-LID-NORMALIZATION. Requires sql/migrations/0003_language_normalization.sql.
    # See language_id.py / text_normalize.py for what computes these.
    Language = Column(Text, nullable=True)
    NormalizedText = Column(Text, nullable=True)
    ThreadId = Column(Integer, nullable=True)
    # Z3-D31-SEARCH. Requires sql/migrations/0004_search_index.sql. Marked
    # Computed() so SQLAlchemy never includes it in an INSERT/UPDATE (and
    # Postgres would reject that anyway, since it's a GENERATED ALWAYS AS
    # ... STORED column) - application code must never assign to this
    # attribute. See that migration file for why 'simple' config was chosen.
    SearchVector = Column(
        TSVECTOR,
        Computed("to_tsvector('simple', coalesce(\"NormalizedText\", \"CommentText\", ''))", persisted=True),
        nullable=True,
    )

    __table_args__ = (
        Index("idx_comments_country_sender", "Country", "SenderId"),
        Index("idx_comments_sender", "SenderId"),
        Index("idx_comments_date", "CommentDate"),
        Index("idx_comments_collection_id", "CollectionId"),
        Index("idx_comments_language", "Language"),
        Index("idx_comments_thread_id", "ThreadId"),
        Index("idx_comments_search_vector", "SearchVector", postgresql_using="gin"),
        Index("idx_comments_channel", "ChannelUserName"),
    )

class SenderCrossCountryStatistic(Base):
    __tablename__ = "SenderCrossCountryStatistics"

    Id = Column(BigInteger, primary_key=True, autoincrement=True)
    SenderId = Column(BigInteger, nullable=False, unique=True)
    UaCommentsCount = Column(Integer, nullable=False)
    RuCommentsCount = Column(Integer, nullable=False)

    __table_args__ = (
        UniqueConstraint("SenderId", name="uq_sender"),
    )

class CollectionRun(Base):
    """One row per collection attempt (checklist Z2 "collection history" /
    Z1 "chain of custody"). Requires sql/migrations/0001_collection_provenance.sql."""
    __tablename__ = "CollectionRuns"

    CollectionId = Column(UUID(as_uuid=True), primary_key=True)
    ChannelUserName = Column(Text, nullable=False)
    Country = Column(Text, nullable=False)
    PostsRequested = Column(Integer, nullable=False)
    CommentsRequested = Column(Integer, nullable=False)
    StartedAtUtc = Column(DateTime(timezone=True), nullable=False)
    FinishedAtUtc = Column(DateTime(timezone=True), nullable=True)
    Status = Column(Text, nullable=False, default="running")
    ErrorMessage = Column(Text, nullable=True)
    RawRowCount = Column(Integer, nullable=True)
    RawSha256 = Column(Text, nullable=True)
    RawSha512 = Column(Text, nullable=True)


class AuditLogEntry(Base):
    """Z1-AUDIT-ACCESS / P1-IB-AUDIT - tamper-evident hash-chained audit log.
    Requires sql/migrations/0002_audit_log.sql. See audit_log.py for the
    hash-chain logic and docs/security_policy.md for what this does and
    does not cover (no RBAC yet - actor is a constant)."""
    __tablename__ = "AuditLog"

    Id = Column(BigInteger, primary_key=True, autoincrement=True)
    OccurredAtUtc = Column(DateTime(timezone=True), nullable=False)
    Actor = Column(Text, nullable=False)
    Operation = Column(Text, nullable=False)
    Resource = Column(Text, nullable=True)
    Status = Column(Text, nullable=False)
    Detail = Column(Text, nullable=True)
    PrevHash = Column(Text, nullable=False)
    Hash = Column(Text, nullable=False)
