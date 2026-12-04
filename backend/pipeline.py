from __future__ import annotations

import asyncio
import logging
from typing import Any

from backend import database as db
from backend.fetcher import fetch_all_sources
from backend.push_service import dispatch_verified_notifications
from backend.verifier import cluster_articles, verify_clusters

logger = logging.getLogger("devpulse.pipeline")

_SCAN_LOCK = asyncio.Lock()

scan_state: dict[str, Any] = {
    "running": False,
    "step": "idle",
    "message": "Hazır",
    "last_result": None,
}


async def run_news_pipeline(trigger: str = "scheduler", send_notifications: bool = True) -> dict[str, Any]:
    if _SCAN_LOCK.locked():
        return {"status": "already_running", "message": "Tarama zaten devam ediyor."}

    async with _SCAN_LOCK:
        run_id = db.create_scan_run()
        scan_state["running"] = True
        scan_state["step"] = "fetching"
        scan_state["message"] = "Google News, Hacker News ve resmi AI/yazılım kaynakları taranıyor..."

        try:
            raw_items = await fetch_all_sources()
            scan_state["step"] = "clustering"
            scan_state["message"] = f"{len(raw_items)} haber çekildi. Çoklu kaynak çapraz kontrolü yapılıyor..."

            clusters = cluster_articles(raw_items)
            existing_hashes = db.get_existing_hashes(limit=600)

            # Zaten veritabanında olanlar için tekrar Gemini çağrısı harcamadan yalnızca yeni kümeleri önceliklendir
            new_clusters = [c for c in clusters if c.cluster_hash not in existing_hashes]
            # Yeni haber yoksa bile en güncel 6 kümeyi kaynak güncellemesi için işle
            target_clusters = new_clusters[:20] if new_clusters else clusters[:6]

            settings = db.get_settings()
            api_key = str(settings.get("gemini_api_key") or "").strip()
            model = str(settings.get("gemini_model") or "gemini-2.5-flash").strip()

            scan_state["step"] = "verifying"
            if api_key:
                scan_state["message"] = f"{len(target_clusters)} haber kümesi Gemini AI ile doğrulanıp Türkçeleştiriliyor..."
            else:
                scan_state["message"] = f"{len(target_clusters)} haber kümesi çoklu kaynak güven skoruyla doğrulanıyor..."

            verified_articles = await verify_clusters(
                clusters=target_clusters,
                api_key=api_key,
                model=model,
                max_articles=20,
            )

            saved_new = 0
            verified_cnt = 0
            for art in verified_articles:
                _, is_new = db.upsert_article(art)
                if is_new:
                    saved_new += 1
                if art["verification_status"] == "verified":
                    verified_cnt += 1

            pushed = 0
            if send_notifications:
                scan_state["step"] = "notifying"
                scan_state["message"] = "Doğrulanmış önemli gelişmeler için iOS bildirimleri kontrol ediliyor..."
                pushed = dispatch_verified_notifications(max_per_run=2)

            summary_msg = (
                f"{len(raw_items)} ham öğeden {len(clusters)} konu kümelendi; "
                f"{saved_new} yeni haber kaydedildi, {verified_cnt} haber doğrulandı, "
                f"{pushed} bildirim gönderildi ({trigger})."
            )
            db.finish_scan_run(
                run_id=run_id,
                raw_count=len(raw_items),
                clustered_count=len(clusters),
                saved_count=saved_new,
                verified_count=verified_cnt,
                pushed_count=pushed,
                status="completed",
                message=summary_msg,
            )
            result = {
                "status": "completed",
                "raw_count": len(raw_items),
                "clustered_count": len(clusters),
                "saved_count": saved_new,
                "verified_count": verified_cnt,
                "pushed_count": pushed,
                "ai_used": bool(api_key),
                "message": summary_msg,
            }
            scan_state["last_result"] = result
            scan_state["step"] = "idle"
            scan_state["message"] = summary_msg
            logger.info(summary_msg)
            return result
        except Exception as exc:
            err = f"Tarama sırasında hata oluştu: {exc}"
            logger.exception(err)
            db.finish_scan_run(run_id, 0, 0, 0, 0, 0, status="error", message=err)
            scan_state["step"] = "error"
            scan_state["message"] = err
            return {"status": "error", "message": err}
        finally:
            scan_state["running"] = False
