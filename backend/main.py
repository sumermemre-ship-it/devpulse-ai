from __future__ import annotations

import asyncio
import inspect
import logging
from contextlib import asynccontextmanager
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend import database as db
from backend.config import FRONTEND_DIR, NEWS_SOURCES
from backend.pipeline import run_news_pipeline, scan_state
from backend.push_service import ensure_vapid_keys, get_vapid_public_key, send_push_to_all

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("devpulse.main")

scheduler = AsyncIOScheduler()
JOB_ID = "devpulse_periodic_scan"


def reschedule_scan_job(interval_minutes: int) -> None:
    interval = max(5, min(360, int(interval_minutes)))
    if scheduler.get_job(JOB_ID):
        scheduler.reschedule_job(JOB_ID, trigger="interval", minutes=interval)
    else:
        scheduler.add_job(
            run_news_pipeline,
            "interval",
            minutes=interval,
            id=JOB_ID,
            kwargs={"trigger": "scheduler", "send_notifications": True},
            replace_existing=True,
        )
    logger.info("Otomatik haber tarama aralığı %d dakika olarak ayarlandı.", interval)


async def _initial_bootstrap_scan() -> None:
    await asyncio.sleep(2)
    stats = db.get_stats()
    if stats["total_articles"] == 0:
        logger.info("Veritabanı boş — ilk haber taraması başlatılıyor...")
        await run_news_pipeline(trigger="startup", send_notifications=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    ensure_vapid_keys()
    settings = db.get_settings()
    reschedule_scan_job(int(settings.get("scan_interval_minutes", 30)))
    scheduler.start()
    asyncio.create_task(_initial_bootstrap_scan())
    logger.info("DevPulse AI sunucusu hazır.")
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)


_fastapi_kwargs: dict[str, Any] = {
    "title": "DevPulse AI",
    "description": "Doğrulanmış Yapay Zeka ve Programlama Haberleri — iOS PWA & Web Push",
    "version": "1.0.0",
    "lifespan": lifespan,
}
if "telemetry" in inspect.signature(FastAPI.__init__).parameters:
    _fastapi_kwargs["telemetry"] = {"tracing": False, "metrics": False, "logs": False}

app = FastAPI(**_fastapi_kwargs)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class PushKeys(BaseModel):
    p256dh: str
    auth: str


class SubscriptionPayload(BaseModel):
    endpoint: str
    keys: PushKeys
    device_name: str = Field(default="iPhone / Safari PWA", max_length=80)


class UnsubscribePayload(BaseModel):
    endpoint: str


class SettingsUpdatePayload(BaseModel):
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    scan_interval_minutes: int | None = Field(default=None, ge=5, le=360)
    min_verification_score: int | None = Field(default=None, ge=40, le=98)
    min_importance_score: int | None = Field(default=None, ge=30, le=98)
    daily_notification_limit: int | None = Field(default=None, ge=1, le=30)
    quiet_hours_enabled: bool | None = None
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None
    categories: list[str] | None = None
    notifications_enabled: bool | None = None


def _mask_settings(raw: dict[str, Any]) -> dict[str, Any]:
    out = dict(raw)
    key = str(out.get("gemini_api_key") or "").strip()
    out["has_gemini_api_key"] = bool(key)
    out["gemini_api_key_masked"] = (f"{key[:6]}•••{key[-4:]}" if len(key) >= 12 else ("••••••" if key else ""))
    out.pop("gemini_api_key", None)
    return out


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    return {"status": "ok", "app": "DevPulse AI", "scan": scan_state}


@app.get("/api/stats")
def api_stats() -> dict[str, Any]:
    stats = db.get_stats()
    settings = db.get_settings()
    return {
        **stats,
        "scan_state": scan_state,
        "ai_verification_active": bool(str(settings.get("gemini_api_key") or "").strip()),
        "sources_count": len(NEWS_SOURCES),
    }


@app.get("/api/sources")
def api_sources() -> dict[str, Any]:
    return {
        "sources": [
            {
                "id": s["id"],
                "name": s["name"],
                "tier": s["tier"],
                "category_hint": s["category_hint"],
            }
            for s in NEWS_SOURCES
        ]
    }


@app.get("/api/articles")
def api_list_articles(
    category: str = Query(default="all"),
    verified_only: bool = Query(default=False),
    bookmarked_only: bool = Query(default=False),
    search: str | None = Query(default=None),
    limit: int = Query(default=40, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    items = db.list_articles(
        category=category,
        verified_only=verified_only,
        bookmarked_only=bookmarked_only,
        search=search,
        limit=limit,
        offset=offset,
    )
    return {"items": items, "count": len(items)}


@app.get("/api/articles/{article_id}")
def api_get_article(article_id: int) -> dict[str, Any]:
    art = db.get_article(article_id)
    if not art:
        raise HTTPException(status_code=404, detail="Haber bulunamadı")
    return art


@app.post("/api/articles/{article_id}/bookmark")
def api_toggle_bookmark(article_id: int) -> dict[str, Any]:
    art = db.toggle_bookmark(article_id)
    if not art:
        raise HTTPException(status_code=404, detail="Haber bulunamadı")
    return art


@app.post("/api/articles/{article_id}/notify")
def api_notify_article(article_id: int) -> dict[str, Any]:
    """Belirli bir haberi manuel olarak cihaza bildirim şeklinde gönderir."""
    art = db.get_article(article_id)
    if not art:
        raise HTTPException(status_code=404, detail="Haber bulunamadı")
    res = send_push_to_all(
        title=f"✓ {art['title_tr']}"[:110],
        body=f"{art['push_text']} (%{art['verification_score']} doğrulandı)"[:180],
        url=f"/?article={art['id']}",
        article_id=art["id"],
        tag=f"article-{art['id']}",
    )
    if res["sent"] > 0:
        db.mark_article_notified(art["id"])
    return res


@app.post("/api/scan")
async def api_trigger_scan(background_tasks: BackgroundTasks, sync: bool = Query(default=False)) -> dict[str, Any]:
    if scan_state["running"]:
        return {"status": "already_running", "scan_state": scan_state}
    if sync:
        result = await run_news_pipeline(trigger="manual", send_notifications=True)
        return result
    background_tasks.add_task(run_news_pipeline, "manual", True)
    return {"status": "started", "message": "Haber tarama ve doğrulama başlatıldı."}


@app.get("/api/scan/status")
def api_scan_status() -> dict[str, Any]:
    return scan_state


@app.get("/api/push/vapid-public-key")
def api_vapid_public_key() -> dict[str, str]:
    return {"publicKey": get_vapid_public_key()}


@app.post("/api/push/subscribe")
def api_push_subscribe(payload: SubscriptionPayload, request: Request) -> dict[str, Any]:
    ua = request.headers.get("user-agent", "")[:240]
    saved = db.save_subscription(
        endpoint=payload.endpoint,
        p256dh=payload.keys.p256dh,
        auth=payload.keys.auth,
        device_name=payload.device_name,
        user_agent=ua,
    )
    return {"status": "subscribed", "id": saved["id"], "device_name": saved["device_name"]}


@app.post("/api/push/unsubscribe")
def api_push_unsubscribe(payload: UnsubscribePayload) -> dict[str, Any]:
    removed = db.delete_subscription(payload.endpoint)
    return {"status": "unsubscribed", "removed": removed}


@app.get("/api/push/subscriptions")
def api_push_subscriptions() -> dict[str, Any]:
    subs = db.list_subscriptions()
    return {
        "count": len(subs),
        "items": [
            {
                "id": s["id"],
                "device_name": s["device_name"],
                "created_at": s["created_at"],
                "last_sent_at": s["last_sent_at"],
                "endpoint_preview": s["endpoint"][:46] + "…",
            }
            for s in subs
        ],
    }


@app.post("/api/push/test")
def api_push_test() -> dict[str, Any]:
    res = send_push_to_all(
        title="DevPulse AI · Test Bildirimi ✓",
        body="Harika! iOS bildirim bağlantın aktif. Doğrulanmış yapay zeka ve yazılım haberleri artık doğrudan telefonuna gelecek.",
        url="/",
        article_id=None,
        tag="devpulse-test",
    )
    return res


@app.get("/api/notifications")
def api_notification_logs(limit: int = Query(default=40, ge=1, le=100)) -> dict[str, Any]:
    return {"items": db.list_notification_logs(limit=limit)}


@app.get("/api/settings")
def api_get_settings() -> dict[str, Any]:
    return _mask_settings(db.get_settings())


@app.put("/api/settings")
def api_update_settings(payload: SettingsUpdatePayload) -> dict[str, Any]:
    data = payload.model_dump(exclude_none=True)
    # Boş olmayan veya açıkça temizlenen API key yönetimi
    if "gemini_api_key" in data and data["gemini_api_key"] == "__UNCHANGED__":
        data.pop("gemini_api_key")
    updated = db.update_settings(data)
    if "scan_interval_minutes" in data:
        reschedule_scan_job(int(updated["scan_interval_minutes"]))
    return _mask_settings(updated)


# Service Worker & Manifest kesinlikle cachelenmeden ve root scope ile sunulmalı
@app.get("/sw.js")
def serve_sw():
    sw_path = FRONTEND_DIR / "sw.js"
    return FileResponse(
        sw_path,
        media_type="application/javascript",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Service-Worker-Allowed": "/",
        },
    )


@app.get("/manifest.json")
def serve_manifest():
    return FileResponse(
        FRONTEND_DIR / "manifest.json",
        media_type="application/manifest+json",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/")
def serve_index():
    return FileResponse(FRONTEND_DIR / "index.html", headers={"Cache-Control": "no-cache"})


if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
