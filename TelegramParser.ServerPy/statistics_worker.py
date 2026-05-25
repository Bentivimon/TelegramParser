import asyncio
import logging

class StatisticsUpdateWorker:
    def __init__(self, queue, management_service, logger=None):
        self._queue = queue
        self._management_service = management_service
        self._logger = logger or logging.getLogger(__name__)

    async def run(self, stop_event: asyncio.Event):
        self._logger.info("StatisticsUpdateWorker started.")
        try:
            while not stop_event.is_set():
                try:
                    await self._queue._queue.get()  # чекати сигнал
                    await self._management_service.run_update_sender_cross_country_statistics_async()
                    await self._management_service.run_data_analysis_async()
                except asyncio.CancelledError:
                    break
                except Exception as ex:
                    self._logger.error("Error while running statistics update: %s", ex)
        finally:
            self._logger.info("StatisticsUpdateWorker stopping.")
