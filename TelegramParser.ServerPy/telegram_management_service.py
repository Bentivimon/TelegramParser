import asyncio
import csv
import io
import aiohttp
from telethon.tl.types import Channel, Message
from sqlalchemy import Column, BigInteger, Integer, Text, DateTime
from sqlalchemy.orm import declarative_base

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

class TelegramManagementService:
    def __init__(self, unit_of_work, auth_service, statistics_queue, data_analysis_urls, logger):
        self._unit_of_work = unit_of_work
        self._auth_service = auth_service
        self._statistics_queue = statistics_queue
        self._data_analysis_urls = data_analysis_urls or []
        self._logger = logger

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

        # collect comments
        entities = await self._collect_comment_entities(client, channel, posts, channel_username, comments_count,
                                                        country)

        # enqueue statistics update
        await self._statistics_queue.queue_update_async()

        # build CSV
        return self._generate_csv_from_entities(entities)

    async def _collect_comment_entities(self, client, channel, posts, channel_username, comments_count, country):
        entities = []
        for msg in posts:
            if msg.replies and msg.replies.replies > 0:
                async for reply in client.iter_messages(channel, reply_to=msg.id, limit=comments_count):
                    comment_date = getattr(reply, "date", None)
                    comment_text = (reply.message or "").replace("\r", " ").replace("\n", " ")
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
                        entity = CommentEntity(
                            ChannelUserName=channel_username,
                            PostId=msg.id,
                            CommentId=reply.id,
                            CommentDate=comment_date,
                            CommentText=comment_text,
                            SenderId=reply.sender_id or -1,
                            Country=country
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
        await self._unit_of_work.save_changes()
        return entities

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

        async with aiohttp.ClientSession() as session:
            headers = {"ApiToken": "***REMOVED***"}
            for url in self._data_analysis_urls:
                if not url.strip():
                    continue
                try:
                    analyze_url = f"{url.rstrip('/')}/analyze"
                    async with session.post(analyze_url, json={}, headers=headers) as resp:
                        if resp.status != 200:
                            self._logger.warning("Data analysis POST to %s returned %s", analyze_url, resp.status)
                        else:
                            self._logger.info("Data analysis POST to %s succeeded.", analyze_url)
                except Exception as ex:
                    self._logger.error("Failed to POST data analysis request to %s: %s", url, ex)
