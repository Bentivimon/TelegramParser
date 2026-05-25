from sqlalchemy.future import select
from sqlalchemy.ext.asyncio import AsyncSession
from models import Comment, SenderCrossCountryStatistic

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

    async def get_by_post_comment_and_channel(self, channelUserName, postId, commentId):
        stmt = select(Comment).where(
            Comment.ChannelUserName == channelUserName,
            Comment.PostId == postId,
            Comment.CommentId == commentId
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()