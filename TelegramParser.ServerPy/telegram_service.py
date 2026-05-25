from telethon import TelegramClient
import os
import asyncio
from telethon.errors import SessionPasswordNeededError

def make_session_name(app_id: int, app_hash: str) -> str:
    return f"{str(app_id)[:10]}_{app_hash[:10]}"

class TelegramAuthService:
    def __init__(self, app_id: int, app_hash: str):
        os.makedirs("./sessions", exist_ok=True)
        session_name = make_session_name(app_id, app_hash)
        session_path = f"./sessions/{session_name}.session"
        self.client = TelegramClient(session_path, app_id, app_hash)
        self.qr = None

    async def ensure_authorized(self):
        await self.client.connect()
        if await self.client.is_user_authorized():
            me = await self.client.get_me()
            return {"status": "authorized", "username": me.username}
        return {"status": "need_qr"}

    async def start_qr_login(self):
        await self.client.connect()
        self.qr = await self.client.qr_login()
        return self.qr.url  # tg://login?token=...

    async def confirm_qr(self):
        if not self.qr:
            return {"status": "error", "message": "QR not started"}
        try:
            me = await self.qr.wait(timeout=300)
            return {"status": "authorized", "username": me.username}
        except asyncio.TimeoutError:
            return {"status": "pending", "message": "QR відскановано, але ще не підтверджено у Telegram"}
        except SessionPasswordNeededError:
            # сигналізуємо фронту, що треба пароль
            return {"status": "need_password", "message": "Account has 2FA enabled, please enter password"}

    async def provide_password(self, password: str):
        await self.client.connect()
        try:
            me = await self.client.sign_in(password=password)
            return {"status": "authorized", "username": me.username}
        except Exception as e:
            return {"status": "error", "message": str(e)}
