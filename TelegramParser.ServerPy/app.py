from fastapi import FastAPI, APIRouter, Depends, HTTPException, Response
import asyncio
import logging
import os

import rbac
from datetime import datetime, timezone
from db import async_session
from services import UnitOfWork
from telegram_management_service import TelegramManagementService
from statistics_queue import StatisticsUpdateQueue
from statistics_worker import StatisticsUpdateWorker
from auth_manager import AuthServiceManager
from typing import List
from pydantic import BaseModel
from io import BytesIO
from openpyxl import Workbook

class QRStartRequest(BaseModel):
    app_id: int
    app_hash: str

class ConfirmRequest(BaseModel):
    sessionId: str

class PasswordRequest(BaseModel):
    sessionId: str
    password: str

class ExportCommentsRequest(BaseModel):
    senderIds: List[int]
    country: str  # "UK", "RU", "Both"

# ===== API KEY / RBAC =====
# Z1-SECRETS: the single legacy key is still read from the environment
# here (see .env.example / docker-compose.yml) purely so startup fails
# loudly and immediately if access control is unconfigured altogether,
# rather than silently starting a server where every request gets 403.
# rbac.py is what actually authenticates/authorizes requests now - see
# its module docstring for the MANAGEMENT_API_KEYS registry format and
# the legacy single-key fallback it still supports.
if not os.environ.get("MANAGEMENT_API_KEYS") and not os.environ.get("MANAGEMENT_API_KEY"):
    raise RuntimeError(
        "neither MANAGEMENT_API_KEYS nor MANAGEMENT_API_KEY is set - see .env.example"
    )

# ===== FASTAPI APP =====
stop_event = asyncio.Event()

async def lifespan(app: FastAPI):
    # startup
    async def worker_task():
        async with async_session() as session:
            uow = UnitOfWork(session)
            mgmt = TelegramManagementService(uow, auth_manager, queue, data_analysis_urls, logger)
            worker = StatisticsUpdateWorker(queue, mgmt, logger)
            await worker.run(stop_event)
    asyncio.create_task(worker_task())

    yield  # тут FastAPI тримає життєвий цикл

    # shutdown
    stop_event.set()

app = FastAPI(lifespan=lifespan)

# ===== ROUTER =====
router = APIRouter(
    prefix="/api/telegram",
    tags=["Telegram"],
    dependencies=[Depends(rbac.get_identity)]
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
async def get_sender_cross_country_statistics(
    service: TelegramManagementService = Depends(get_management_service),
    identity: rbac.Identity = Depends(rbac.require_permission("stats_query")),
):
    result = await service.get_sender_cross_country_statistics()
    await service.audit(identity.actor, "stats_query", "senders", "success", f"rows={len(result)}")
    return result

@router.get("/stats/senders/{sender_id}/comments")
async def get_comments_by_sender(
    sender_id: int,
    country: str | None = None,
    order: str = "asc",
    service: TelegramManagementService = Depends(get_management_service),
    identity: rbac.Identity = Depends(rbac.require_permission("stats_query")),
):
    result = await service.get_comments_by_sender(sender_id, country, order)
    await service.audit(identity.actor, "stats_query", f"sender_id={sender_id}", "success", f"rows={len(result)}")
    return result

@router.post("/comments/export_excel")
async def export_comments_excel(
    req: ExportCommentsRequest,
    service: TelegramManagementService = Depends(get_management_service),
    identity: rbac.Identity = Depends(rbac.require_permission("export_excel")),
):
    comments = await service.get_comments_for_senders(req.senderIds, req.country)
    await service.audit(identity.actor, "export_excel", f"country={req.country} senders={len(req.senderIds)}",
                         "success", f"rows={len(comments)}")

    wb = Workbook()
    ws = wb.active
    ws.title = "Comments"

    # заголовки
    ws.append(["ChannelUserName", "PostId", "CommentId", "CommentDate", "CommentText", "SenderId", "Country"])

    # дані
    for c in comments:
        ws.append([
            c["ChannelUserName"],
            c["PostId"],
            c["CommentId"],
            c["CommentDate"],
            c["CommentText"],
            c["SenderId"],
            c["Country"]
        ])

    # зберігаємо у пам'ять
    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)

    # назва файлу з датою/часом
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"comments_export_{req.country}_{timestamp}.xlsx"

    return Response(
        content=stream.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

def _parse_search_date(value: str | None, param_name: str):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"invalid {param_name}: {value!r} (expected ISO 8601)")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed

MAX_SEARCH_EXPORT_ROWS = 50000  # not yet scale-tested against a 100k-message
# corpus - see docs/requirements.md's "П3. Пошук" acceptance criterion and
# STAGE_1_RESULTS.md.

@router.get("/comments/search")
async def search_comments(
    q: str | None = None,
    country: str | None = None,
    language: str | None = None,
    sender_id: int | None = None,
    channel: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = 50,
    offset: int = 0,
    service: TelegramManagementService = Depends(get_management_service),
    identity: rbac.Identity = Depends(rbac.require_permission("search")),
):
    parsed_from = _parse_search_date(date_from, "date_from")
    parsed_to = _parse_search_date(date_to, "date_to")
    limit = max(1, min(limit, 500))
    results, mode = await service.search_comments(
        q, country, language, sender_id, channel, parsed_from, parsed_to, limit, offset)
    detail = f"q={q!r} country={country} language={language} mode={mode} rows={len(results)}"
    await service.audit(identity.actor, "search", channel or "*", "success", detail)
    return {"results": results, "mode": mode, "count": len(results), "limit": limit, "offset": offset}

@router.get("/comments/search/export")
async def export_search_comments(
    format: str = "csv",
    q: str | None = None,
    country: str | None = None,
    language: str | None = None,
    sender_id: int | None = None,
    channel: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    service: TelegramManagementService = Depends(get_management_service),
    identity: rbac.Identity = Depends(rbac.require_permission("export_search")),
):
    if format not in ("csv", "jsonl", "xlsx"):
        raise HTTPException(status_code=400, detail=f"unsupported format: {format!r} (use csv, jsonl or xlsx)")
    parsed_from = _parse_search_date(date_from, "date_from")
    parsed_to = _parse_search_date(date_to, "date_to")
    try:
        write_result, mode = await service.export_search_results(
            q, country, language, sender_id, channel, parsed_from, parsed_to,
            format, MAX_SEARCH_EXPORT_ROWS, actor=identity.actor)
    except Exception as ex:
        await service.audit(identity.actor, "export_search", channel or "*", "error",
                             f"q={q!r} format={format} error={ex}")
        raise

    detail = f"q={q!r} country={country} language={language} mode={mode} format={format} rows={write_result.row_count} export_id={write_result.export_id}"
    await service.audit(identity.actor, "export_search", channel or "*", "success", detail)

    media_types = {
        "csv": "text/csv",
        "jsonl": "application/x-ndjson",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }
    with open(write_result.export_path, "rb") as f:
        data = f.read()
    return Response(
        content=data,
        media_type=media_types[format],
        headers={
            "Content-Disposition": f"attachment; filename=export_{write_result.export_id}.{format}",
            "X-Export-Id": write_result.export_id,
            "X-Export-Sha256": write_result.sha256,
            "X-Search-Mode": mode,
        }
    )

@router.get("/comments/channel/{channelId}")
async def get_comments_for_post(
    channelId: str, sessionId: str, posts: int, comments: int, country: str,
    service: TelegramManagementService = Depends(get_management_service),
    identity: rbac.Identity = Depends(rbac.require_permission("collect")),
):
    detail = f"posts={posts} comments={comments} country={country}"
    try:
        result = await service.get_comments_async(sessionId, channelId, posts, comments, country)
    except Exception as ex:
        await service.audit(identity.actor, "collect", channelId, "error", f"{detail} error={ex}")
        raise
    await service.audit(identity.actor, "collect", channelId, "success", detail)
    await queue.queue_update_async()
    return Response(content=result, media_type="text/csv")

@router.post("/qr/start")
async def start_qr(req: QRStartRequest, identity: rbac.Identity = Depends(rbac.require_permission("qr_manage"))):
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
async def confirm_qr(req: ConfirmRequest, identity: rbac.Identity = Depends(rbac.require_permission("qr_manage"))):
    service = auth_manager.get_service(req.sessionId)
    if not service:
        return {"status": "error", "message": "Session not found"}
    return await service.confirm_qr()

@router.post("/qr/check")
async def check_qr(sessionId: str, identity: rbac.Identity = Depends(rbac.require_permission("qr_manage"))):
    service = auth_manager.get_service(sessionId)
    if not service:
        return {"status": "error", "message": "Session not found"}
    return await service.ensure_authorized()

@router.post("/qr/password")
async def qr_password(req: PasswordRequest, identity: rbac.Identity = Depends(rbac.require_permission("qr_manage"))):
    service = auth_manager.get_service(req.sessionId)
    if not service:
        return {"status": "error", "message": "Session not found"}
    return await service.provide_password(req.password)

# ===== REGISTER ROUTER =====
app.include_router(router)