from sqlalchemy import Column, Integer, BigInteger, Text, DateTime, Index, UniqueConstraint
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

    __table_args__ = (
        Index("idx_comments_country_sender", "Country", "SenderId"),
        Index("idx_comments_sender", "SenderId"),
        Index("idx_comments_date", "CommentDate"),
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