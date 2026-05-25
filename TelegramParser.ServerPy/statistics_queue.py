import asyncio

class StatisticsUpdateQueue:
    def __init__(self):
        self._queue = asyncio.Queue()

    async def queue_update_async(self):
        await self._queue.put(True)

    async def reader(self):
        while True:
            item = await self._queue.get()
            yield item
