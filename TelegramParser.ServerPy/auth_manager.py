import uuid
from telegram_service import TelegramAuthService

class AuthServiceManager:
    def __init__(self):
        self._services = {}  # session_id -> service
        self._by_app = {}    # (app_id, app_hash) -> session_id

    def create_service(self, app_id: int, app_hash: str) -> str:
        key = (app_id, app_hash)
        if key in self._by_app:
            # вже існує — повертаємо існуючий session_id
            return self._by_app[key]

        session_id = str(uuid.uuid4())
        service = TelegramAuthService(app_id, app_hash)
        self._services[session_id] = service
        self._by_app[key] = session_id
        return session_id

    def get_service(self, session_id: str):
        return self._services.get(session_id)

    def drop_service(self, session_id: str):
        if session_id in self._services:
            service = self._services.pop(session_id)
            # прибираємо з _by_app теж
            key = (service.app_id, service.app_hash)
            if key in self._by_app:
                del self._by_app[key]

    def get_client_by_session_id(self, session_id: str):
        service = self.get_service(session_id)
        if not service:
            return None
        return service.client
