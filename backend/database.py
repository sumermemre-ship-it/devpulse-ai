from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any

from backend.config import DB_PATH, DEFAULT_SETTINGS

_DB_LOCK = threading.RLock()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db() -> None:
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS articles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cluster_hash TEXT UNIQUE NOT NULL,
                    title_tr TEXT NOT NULL,
                    title_orig TEXT NOT NULL,
                    summary_tr TEXT NOT NULL,
                    push_text TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'ai',
                    verification_score INTEGER NOT NULL DEFAULT 0,
                    importance_score INTEGER NOT NULL DEFAULT 0,
                    verification_status TEXT NOT NULL DEFAULT 'developing',
                    verification_note_tr TEXT NOT NULL DEFAULT '',
                    sources_json TEXT NOT NULL DEFAULT '[]',
                    source_count INTEGER NOT NULL DEFAULT 1,
                    primary_url TEXT NOT NULL,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    published_at TEXT NOT NULL,
                    fetched_at TEXT NOT NULL,
                    notified INTEGER NOT NULL DEFAULT 0,
                    notified_at TEXT,
                    is_bookmarked INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_articles_published ON articles(published_at DESC);
                CREATE INDEX IF NOT EXISTS idx_articles_fetched ON articles(fetched_at DESC);
                CREATE INDEX IF NOT EXISTS idx_articles_status ON articles(verification_status);
                CREATE INDEX IF NOT EXISTS idx_articles_category ON articles(category);

                CREATE TABLE IF NOT EXISTS push_subscriptions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    endpoint TEXT UNIQUE NOT NULL,
                    p256dh TEXT NOT NULL,
                    auth TEXT NOT NULL,
                    device_name TEXT NOT NULL DEFAULT 'iOS / Web Cihazı',
                    user_agent TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    last_sent_at TEXT
                );

                CREATE TABLE IF NOT EXISTS notification_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    article_id INTEGER,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    url TEXT NOT NULL DEFAULT '/',
                    sent_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'sent',
                    delivered_count INTEGER NOT NULL DEFAULT 0,
                    error TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scan_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    raw_count INTEGER NOT NULL DEFAULT 0,
                    clustered_count INTEGER NOT NULL DEFAULT 0,
                    saved_count INTEGER NOT NULL DEFAULT 0,
                    verified_count INTEGER NOT NULL DEFAULT 0,
                    pushed_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'running',
                    message TEXT NOT NULL DEFAULT ''
                );
                """
            )
            for k, v in DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (k, json.dumps(v, ensure_ascii=False)),
                )
            conn.commit()
        finally:
            conn.close()


def get_settings() -> dict[str, Any]:
    with _DB_LOCK:
        conn = _connect()
        try:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            result = dict(DEFAULT_SETTINGS)
            for row in rows:
                try:
                    result[row["key"]] = json.loads(row["value"])
                except json.JSONDecodeError:
                    result[row["key"]] = row["value"]
            return result
        finally:
            conn.close()


def update_settings(updates: dict[str, Any]) -> dict[str, Any]:
    with _DB_LOCK:
        conn = _connect()
        try:
            for k, v in updates.items():
                if k not in DEFAULT_SETTINGS:
                    continue
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (k, json.dumps(v, ensure_ascii=False)),
                )
            conn.commit()
        finally:
            conn.close()
    return get_settings()


def _row_to_article(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["sources"] = json.loads(d.pop("sources_json", "[]") or "[]")
    d["tags"] = json.loads(d.pop("tags_json", "[]") or "[]")
    d["notified"] = bool(d["notified"])
    d["is_bookmarked"] = bool(d["is_bookmarked"])
    return d


def upsert_article(article: dict[str, Any]) -> tuple[int, bool]:
    """Makaleyi ekler veya günceller. (article_id, is_new) döner."""
    with _DB_LOCK:
        conn = _connect()
        try:
            existing = conn.execute(
                "SELECT id, sources_json, verification_score, notified, is_bookmarked FROM articles WHERE cluster_hash = ?",
                (article["cluster_hash"],),
            ).fetchone()
            sources_json = json.dumps(article.get("sources", []), ensure_ascii=False)
            tags_json = json.dumps(article.get("tags", []), ensure_ascii=False)
            source_count = len(article.get("sources", [])) or 1

            if existing:
                # Yeni kaynaklar eklendiyse veya doğrulama skoru yükseldiyse güncelle
                old_sources = json.loads(existing["sources_json"] or "[]")
                merged_map = {s.get("url", s.get("name", "")): s for s in old_sources}
                for s in article.get("sources", []):
                    merged_map[s.get("url", s.get("name", ""))] = s
                merged_sources = list(merged_map.values())
                new_score = max(int(existing["verification_score"]), int(article["verification_score"]))

                conn.execute(
                    """
                    UPDATE articles
                    SET sources_json = ?,
                        source_count = ?,
                        verification_score = ?,
                        verification_status = CASE WHEN ? >= 72 THEN 'verified' ELSE verification_status END,
                        verification_note_tr = CASE WHEN ? > verification_score THEN ? ELSE verification_note_tr END,
                        fetched_at = ?
                    WHERE id = ?
                    """,
                    (
                        json.dumps(merged_sources, ensure_ascii=False),
                        len(merged_sources),
                        new_score,
                        new_score,
                        int(article["verification_score"]),
                        article.get("verification_note_tr", ""),
                        utc_now_iso(),
                        existing["id"],
                    ),
                )
                conn.commit()
                return int(existing["id"]), False

            cur = conn.execute(
                """
                INSERT INTO articles (
                    cluster_hash, title_tr, title_orig, summary_tr, push_text,
                    category, verification_score, importance_score,
                    verification_status, verification_note_tr,
                    sources_json, source_count, primary_url, tags_json,
                    published_at, fetched_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    article["cluster_hash"],
                    article["title_tr"],
                    article["title_orig"],
                    article["summary_tr"],
                    article["push_text"],
                    article["category"],
                    int(article["verification_score"]),
                    int(article["importance_score"]),
                    article["verification_status"],
                    article["verification_note_tr"],
                    sources_json,
                    source_count,
                    article["primary_url"],
                    tags_json,
                    article["published_at"],
                    utc_now_iso(),
                ),
            )
            conn.commit()
            return int(cur.lastrowid), True
        finally:
            conn.close()


def get_article(article_id: int) -> dict[str, Any] | None:
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
            return _row_to_article(row) if row else None
        finally:
            conn.close()


def get_existing_hashes(limit: int = 500) -> set[str]:
    with _DB_LOCK:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT cluster_hash FROM articles ORDER BY fetched_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return {r["cluster_hash"] for r in rows}
        finally:
            conn.close()


def list_articles(
    category: str | None = None,
    verified_only: bool = False,
    bookmarked_only: bool = False,
    search: str | None = None,
    limit: int = 40,
    offset: int = 0,
) -> list[dict[str, Any]]:
    with _DB_LOCK:
        conn = _connect()
        try:
            clauses: list[str] = []
            params: list[Any] = []
            if category and category != "all":
                clauses.append("category = ?")
                params.append(category)
            if verified_only:
                clauses.append("verification_status = 'verified'")
            if bookmarked_only:
                clauses.append("is_bookmarked = 1")
            if search:
                like = f"%{search.strip()}%"
                clauses.append("(title_tr LIKE ? OR title_orig LIKE ? OR summary_tr LIKE ? OR tags_json LIKE ?)")
                params.extend([like, like, like, like])

            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            sql = f"""
                SELECT * FROM articles
                {where}
                ORDER BY published_at DESC, verification_score DESC
                LIMIT ? OFFSET ?
            """
            params.extend([limit, offset])
            rows = conn.execute(sql, params).fetchall()
            return [_row_to_article(r) for r in rows]
        finally:
            conn.close()


def toggle_bookmark(article_id: int) -> dict[str, Any] | None:
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute("SELECT is_bookmarked FROM articles WHERE id = ?", (article_id,)).fetchone()
            if not row:
                return None
            new_val = 0 if row["is_bookmarked"] else 1
            conn.execute("UPDATE articles SET is_bookmarked = ? WHERE id = ?", (new_val, article_id))
            conn.commit()
            updated = conn.execute("SELECT * FROM articles WHERE id = ?", (article_id,)).fetchone()
            return _row_to_article(updated) if updated else None
        finally:
            conn.close()


def mark_article_notified(article_id: int) -> None:
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                "UPDATE articles SET notified = 1, notified_at = ? WHERE id = ?",
                (utc_now_iso(), article_id),
            )
            conn.commit()
        finally:
            conn.close()


def get_unnotified_candidates(
    min_verification_score: int,
    min_importance_score: int,
    categories: list[str],
    limit: int = 5,
) -> list[dict[str, Any]]:
    with _DB_LOCK:
        conn = _connect()
        try:
            if not categories:
                return []
            placeholders = ",".join("?" for _ in categories)
            sql = f"""
                SELECT * FROM articles
                WHERE notified = 0
                  AND verification_status = 'verified'
                  AND verification_score >= ?
                  AND importance_score >= ?
                  AND category IN ({placeholders})
                ORDER BY importance_score DESC, verification_score DESC, published_at DESC
                LIMIT ?
            """
            params = [min_verification_score, min_importance_score, *categories, limit]
            rows = conn.execute(sql, params).fetchall()
            return [_row_to_article(r) for r in rows]
        finally:
            conn.close()


def count_notifications_sent_since(since_iso: str) -> int:
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM notification_logs WHERE status = 'sent' AND article_id IS NOT NULL AND sent_at >= ?",
                (since_iso,),
            ).fetchone()
            return int(row["cnt"]) if row else 0
        finally:
            conn.close()


def save_subscription(endpoint: str, p256dh: str, auth: str, device_name: str, user_agent: str) -> dict[str, Any]:
    with _DB_LOCK:
        conn = _connect()
        try:
            now = utc_now_iso()
            conn.execute(
                """
                INSERT INTO push_subscriptions (endpoint, p256dh, auth, device_name, user_agent, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(endpoint) DO UPDATE SET
                    p256dh = excluded.p256dh,
                    auth = excluded.auth,
                    device_name = excluded.device_name,
                    user_agent = excluded.user_agent
                """,
                (endpoint, p256dh, auth, device_name, user_agent, now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM push_subscriptions WHERE endpoint = ?", (endpoint,)).fetchone()
            return dict(row)
        finally:
            conn.close()


def delete_subscription(endpoint: str) -> bool:
    with _DB_LOCK:
        conn = _connect()
        try:
            cur = conn.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def list_subscriptions() -> list[dict[str, Any]]:
    with _DB_LOCK:
        conn = _connect()
        try:
            rows = conn.execute("SELECT * FROM push_subscriptions ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def touch_subscription_sent(endpoint: str) -> None:
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute("UPDATE push_subscriptions SET last_sent_at = ? WHERE endpoint = ?", (utc_now_iso(), endpoint))
            conn.commit()
        finally:
            conn.close()


def log_notification(
    article_id: int | None,
    title: str,
    body: str,
    url: str,
    status: str,
    delivered_count: int = 0,
    error: str = "",
) -> int:
    with _DB_LOCK:
        conn = _connect()
        try:
            cur = conn.execute(
                """
                INSERT INTO notification_logs (article_id, title, body, url, sent_at, status, delivered_count, error)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (article_id, title, body, url, utc_now_iso(), status, delivered_count, error),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()


def list_notification_logs(limit: int = 40) -> list[dict[str, Any]]:
    with _DB_LOCK:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT * FROM notification_logs ORDER BY sent_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def create_scan_run() -> int:
    with _DB_LOCK:
        conn = _connect()
        try:
            cur = conn.execute(
                "INSERT INTO scan_runs (started_at, status, message) VALUES (?, 'running', 'Kaynaklar taranıyor...')",
                (utc_now_iso(),),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()


def finish_scan_run(
    run_id: int,
    raw_count: int,
    clustered_count: int,
    saved_count: int,
    verified_count: int,
    pushed_count: int,
    status: str = "completed",
    message: str = "",
) -> None:
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                """
                UPDATE scan_runs
                SET finished_at = ?, raw_count = ?, clustered_count = ?,
                    saved_count = ?, verified_count = ?, pushed_count = ?,
                    status = ?, message = ?
                WHERE id = ?
                """,
                (
                    utc_now_iso(),
                    raw_count,
                    clustered_count,
                    saved_count,
                    verified_count,
                    pushed_count,
                    status,
                    message,
                    run_id,
                ),
            )
            conn.commit()
        finally:
            conn.close()


def get_stats() -> dict[str, Any]:
    with _DB_LOCK:
        conn = _connect()
        try:
            total = conn.execute("SELECT COUNT(*) AS c FROM articles").fetchone()["c"]
            verified = conn.execute("SELECT COUNT(*) AS c FROM articles WHERE verification_status = 'verified'").fetchone()["c"]
            bookmarked = conn.execute("SELECT COUNT(*) AS c FROM articles WHERE is_bookmarked = 1").fetchone()["c"]
            subs = conn.execute("SELECT COUNT(*) AS c FROM push_subscriptions").fetchone()["c"]
            notifs = conn.execute("SELECT COUNT(*) AS c FROM notification_logs WHERE status = 'sent'").fetchone()["c"]
            last_run = conn.execute("SELECT * FROM scan_runs ORDER BY id DESC LIMIT 1").fetchone()
            return {
                "total_articles": total,
                "verified_articles": verified,
                "bookmarked_articles": bookmarked,
                "active_subscriptions": subs,
                "notifications_sent": notifs,
                "last_scan": dict(last_run) if last_run else None,
            }
        finally:
            conn.close()
