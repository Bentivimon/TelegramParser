from repositories import CommentsRepository
from models import SenderCrossCountryStatistic
from sqlalchemy import select, text

class UnitOfWork:
    def __init__(self, session):
        self.session = session
        self._comments_repo = None

    @property
    def comments(self):
        if self._comments_repo is None:
            self._comments_repo = CommentsRepository(self.session)
        return self._comments_repo

    async def save_changes(self):
        await self.session.commit()

    async def execute_update_sender_cross_country_statistics(self):
        await self.session.execute(text("SELECT update_sender_cross_country_statistics();"))
        await self.session.commit()

    async def get_sender_cross_country_statistics(self):
        result = await self.session.execute(select(SenderCrossCountryStatistic))
        return result.scalars().all()