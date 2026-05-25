from fastapi import FastAPI, APIRouter, Depends, Header, HTTPException, Response
import asyncio
import logging

from db import async_session
from services import UnitOfWork
from telegram_management_service import TelegramManagementService
from statistics_queue import StatisticsUpdateQueue
from statistics_worker import StatisticsUpdateWorker
from auth_manager import AuthServiceManager
from pydantic import BaseModel

class QRStartRequest(BaseModel):
    app_id: int
    app_hash: str

class ConfirmRequest(BaseModel):
    sessionId: str

class PasswordRequest(BaseModel):
    sessionId: str
    password: str

# ===== API KEY =====
API_KEY = "***REMOVED***"

async def verify_api_key(x_api_key: str = Header(...)):
    if x_api_key != API_KEY:
        raise HTTPException(status_code=403, detail="Forbidden")

# ===== FASTAPI APP =====
app = FastAPI()

# ===== ROUTER =====
router = APIRouter(
    prefix="/api/telegram",
    tags=["Telegram"],
    dependencies=[Depends(verify_api_key)]
)

queue = StatisticsUpdateQueue()
auth_manager = AuthServiceManager()
data_analysis_urls = [
    "http://channel-audience-app:8000",
    "http://detection-app:8000",
]

logger = logging.getLogger("telegram")

async def get_management_service():
    async with async_session() as session:
        uow = UnitOfWork(session)
        yield TelegramManagementService(uow, auth_manager, queue, data_analysis_urls, logger)

@router.get("/stats/senders")
async def get_sender_cross_country_statistics(service: TelegramManagementService = Depends(get_management_service)):
    return await service.get_sender_cross_country_statistics()

@router.get("/comments/channel/{channelId}")
async def get_comments_for_post(channelId: str, sessionId: str, posts: int, comments: int, country: str,
                                service: TelegramManagementService = Depends(get_management_service)):
    result = await service.get_comments_async(sessionId, channelId, posts, comments, country)
    await queue.queue_update_async()
    return Response(content=result, media_type="text/csv")

@router.post("/qr/start")
async def start_qr(req: QRStartRequest):
    session_id = auth_manager.create_service(req.app_id, req.app_hash)
    service = auth_manager.get_service(session_id)

    # перевіряємо чи вже є авторизація
    status = await service.ensure_authorized()
    if status["status"] == "authorized":
        return {"sessionId": session_id, **status}

    # якщо не авторизований — запускаємо QR
    qr_url = await service.start_qr_login()
    return {"sessionId": session_id, "qrLink": qr_url}

@router.post("/qr/confirm")
async def confirm_qr(req: ConfirmRequest):
    service = auth_manager.get_service(req.sessionId)
    if not service:
        return {"status": "error", "message": "Session not found"}
    return await service.confirm_qr()

@router.post("/qr/check")
async def check_qr(sessionId: str):
    service = auth_manager.get_service(sessionId)
    if not service:
        return {"status": "error", "message": "Session not found"}
    return await service.ensure_authorized()

@router.post("/qr/password")
async def qr_password(req: PasswordRequest):
    service = auth_manager.get_service(req.sessionId)
    if not service:
        return {"status": "error", "message": "Session not found"}
    return await service.provide_password(req.password)

# ===== REGISTER ROUTER =====
app.include_router(router)

# ===== BACKGROUND WORKER =====
stop_event = asyncio.Event()

@app.on_event("startup")
async def startup_event():
    async def worker_task():
        async with async_session() as session:
            uow = UnitOfWork(session)
            mgmt = TelegramManagementService(uow, auth_manager, queue, data_analysis_urls, logger)
            worker = StatisticsUpdateWorker(queue, mgmt, logger)
            await worker.run(stop_event)
    asyncio.create_task(worker_task())

@app.on_event("shutdown")
async def shutdown_event():
    stop_event.set()