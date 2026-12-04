from __future__ import annotations

import base64
import json
import logging
from datetime import datetime, time, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pywebpush import WebPushException, webpush

from backend.config import (
    DATA_DIR,
    ENV_VAPID_PRIVATE_KEY,
    ENV_VAPID_PUBLIC_KEY,
    VAPID_CLAIMS_EMAIL,
    VAPID_PATH,
)
from backend import database as db

logger = logging.getLogger("devpulse.push")

VAPID_PEM_PATH = DATA_DIR / "vapid_private.pem"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def ensure_vapid_keys() -> dict[str, str]:
    """iOS Web Push (VAPID) ECDSA P-256 anahtar çiftini yükler veya otomatik üretir."""
    if ENV_VAPID_PUBLIC_KEY and ENV_VAPID_PRIVATE_KEY:
        return {
            "public_key": ENV_VAPID_PUBLIC_KEY,
            "private_key": ENV_VAPID_PRIVATE_KEY,
        }

    if VAPID_PATH.exists() and VAPID_PEM_PATH.exists():
        try:
            saved = json.loads(VAPID_PATH.read_text(encoding="utf-8"))
            if saved.get("public_key"):
                return {
                    "public_key": saved["public_key"],
                    "private_key": str(VAPID_PEM_PATH),
                }
        except Exception:
            pass

    private_key = ec.generate_private_key(ec.SECP256R1())
    pem_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    pub_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )
    public_b64 = _b64url(pub_bytes)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    VAPID_PEM_PATH.write_bytes(pem_bytes)
    VAPID_PATH.write_text(
        json.dumps(
            {
                "public_key": public_b64,
                "pem_file": str(VAPID_PEM_PATH),
                "claims_email": VAPID_CLAIMS_EMAIL,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    logger.info("Yeni VAPID anahtar çifti oluşturuldu: %s", VAPID_PATH)
    return {
        "public_key": public_b64,
        "private_key": str(VAPID_PEM_PATH),
    }


def get_vapid_public_key() -> str:
    return ensure_vapid_keys()["public_key"]


def is_in_quiet_hours(settings: dict[str, Any], now_utc: datetime | None = None) -> bool:
    if not settings.get("quiet_hours_enabled", True):
        return False
    try:
        tz_name = str(settings.get("timezone") or "Europe/Istanbul")
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = timezone.utc

    now_local = (now_utc or datetime.now(timezone.utc)).astimezone(tz)
    cur_t = now_local.time()

    try:
        sh, sm = [int(x) for x in str(settings.get("quiet_hours_start", "23:30")).split(":")]
        eh, em = [int(x) for x in str(settings.get("quiet_hours_end", "08:00")).split(":")]
        start_t = time(sh, sm)
        end_t = time(eh, em)
    except Exception:
        return False

    if start_t <= end_t:
        return start_t <= cur_t < end_t
    # Gece yarısını aşan aralık (ör. 23:30 - 08:00)
    return cur_t >= start_t or cur_t < end_t


def _today_start_utc_iso(settings: dict[str, Any]) -> str:
    try:
        tz = ZoneInfo(str(settings.get("timezone") or "Europe/Istanbul"))
    except Exception:
        tz = timezone.utc
    local_midnight = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    return local_midnight.astimezone(timezone.utc).isoformat()


def send_push_to_all(
    title: str,
    body: str,
    url: str = "/",
    article_id: int | None = None,
    tag: str = "devpulse-news",
) -> dict[str, Any]:
    """Kayıtlı tüm iOS / tarayıcı aboneliklerine Web Push bildirimi gönderir."""
    subs = db.list_subscriptions()
    if not subs:
        db.log_notification(article_id, title, body, url, status="skipped", delivered_count=0, error="Kayıtlı cihaz yok")
        return {"sent": 0, "failed": 0, "skipped": True, "reason": "Henüz bildirim izni veren cihaz yok."}

    keys = ensure_vapid_keys()
    payload = json.dumps(
        {
            "title": title,
            "body": body,
            "url": url,
            "article_id": article_id,
            "tag": tag,
            "icon": "/icons/icon-192.png",
            "badge": "/icons/icon-192.png",
        },
        ensure_ascii=False,
    )

    sent = 0
    failed = 0
    errors: list[str] = []

    for sub in subs:
        sub_info = {
            "endpoint": sub["endpoint"],
            "keys": {
                "p256dh": sub["p256dh"],
                "auth": sub["auth"],
            },
        }
        try:
            webpush(
                subscription_info=sub_info,
                data=payload,
                vapid_private_key=keys["private_key"],
                vapid_claims={"sub": VAPID_CLAIMS_EMAIL},
                ttl=3600,
                headers={"Urgency": "high"},
            )
            sent += 1
            db.touch_subscription_sent(sub["endpoint"])
        except WebPushException as exc:
            failed += 1
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code in (404, 410):
                logger.info("Süresi dolmuş push aboneliği siliniyor: %s", sub["endpoint"][:48])
                db.delete_subscription(sub["endpoint"])
            else:
                errors.append(f"HTTP {status_code}: {exc}")
                logger.warning("Push gönderim hatası: %s", exc)
        except Exception as exc:
            failed += 1
            errors.append(str(exc))
            logger.warning("Push beklenmeyen hata: %s", exc)

    status = "sent" if sent > 0 else "failed"
    db.log_notification(
        article_id=article_id,
        title=title,
        body=body,
        url=url,
        status=status,
        delivered_count=sent,
        error="; ".join(errors)[:300],
    )
    return {"sent": sent, "failed": failed, "skipped": False, "errors": errors}


def dispatch_verified_notifications(max_per_run: int = 2) -> int:
    """Doğrulanmış, önemli ve henüz bildirilmemiş haberler için kurallara uygun bildirim atar."""
    settings = db.get_settings()
    if not settings.get("notifications_enabled", True):
        return 0
    if is_in_quiet_hours(settings):
        logger.info("Sessiz saatler aktif, bildirim ertelendi.")
        return 0

    subs = db.list_subscriptions()
    if not subs:
        return 0

    daily_limit = int(settings.get("daily_notification_limit", 8))
    sent_today = db.count_notifications_sent_since(_today_start_utc_iso(settings))
    remaining = daily_limit - sent_today
    if remaining <= 0:
        logger.info("Günlük bildirim limiti (%d) doldu.", daily_limit)
        return 0

    budget = min(remaining, max_per_run)
    candidates = db.get_unnotified_candidates(
        min_verification_score=int(settings.get("min_verification_score", 72)),
        min_importance_score=int(settings.get("min_importance_score", 65)),
        categories=list(settings.get("categories") or ["ai", "programming", "tools", "research", "security"]),
        limit=budget,
    )

    pushed = 0
    for art in candidates:
        badge_prefix = "✓ " if art["verification_score"] >= 80 else ""
        title = f"{badge_prefix}{art['title_tr']}"
        body = f"{art['push_text']} ({art['source_count']} kaynak · %{art['verification_score']} doğrulandı)"
        res = send_push_to_all(
            title=title[:110],
            body=body[:180],
            url=f"/?article={art['id']}",
            article_id=art["id"],
            tag=f"article-{art['id']}",
        )
        if res["sent"] > 0:
            db.mark_article_notified(art["id"])
            pushed += 1

    return pushed
