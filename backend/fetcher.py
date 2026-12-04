from __future__ import annotations

import asyncio
import email.utils
import html
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

import feedparser
import httpx
from bs4 import BeautifulSoup

from backend.config import NEWS_SOURCES

logger = logging.getLogger("devpulse.fetcher")

USER_AGENT = (
    "Mozilla/5.0 (compatible; DevPulseAI/1.0; +https://github.com/devpulse-ai) "
    "AppleWebKit/537.36 (KHTML, like Gecko)"
)

TECH_KEYWORDS = {
    "ai", "llm", "gpt", "claude", "gemini", "openai", "anthropic", "deepmind",
    "deepseek", "llama", "mistral", "qwen", "huggingface", "hugging face",
    "model", "neural", "agent", "agentic", "rag", "transformer", "gpu", "nvidia",
    "cuda", "inference", "reasoning", "multimodal", "copilot", "cursor", "windsurf",
    "python", "rust", "typescript", "javascript", "golang", "go ", "c++", "swift",
    "kotlin", "java", "react", "next.js", "nextjs", "vue", "svelte", "node", "bun",
    "deno", "docker", "kubernetes", "linux", "kernel", "postgres", "sqlite", "redis",
    "git", "github", "gitlab", "compiler", "wasm", "webassembly", "api", "sdk",
    "framework", "open source", "open-source", "programming", "developer", "coding",
    "software", "database", "security", "vulnerability", "cve", "zero-day",
    "yapay zeka", "yazılım", "programlama", "geliştirici", "algoritma",
}


@dataclass
class RawArticle:
    title: str
    url: str
    summary: str
    source_id: str
    source_name: str
    publisher_name: str
    tier: str
    weight: float
    category_hint: str
    published_at: datetime
    hn_score: int = 0
    extra: dict[str, Any] = field(default_factory=dict)


def clean_html(raw: str, max_len: int = 420) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    if "<" in text and ">" in text:
        soup = BeautifulSoup(text, "html.parser")
        text = soup.get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rsplit(" ", 1)[0] + "…"
    return text


def parse_entry_date(entry: Any) -> datetime:
    for attr in ("published_parsed", "updated_parsed"):
        parsed = getattr(entry, attr, None) or entry.get(attr)
        if parsed:
            try:
                return datetime(*parsed[:6], tzinfo=timezone.utc)
            except Exception:
                pass
    for attr in ("published", "updated"):
        raw = getattr(entry, attr, None) or entry.get(attr)
        if raw:
            try:
                dt = email.utils.parsedate_to_datetime(raw)
                return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except Exception:
                pass
    return datetime.now(timezone.utc)


def extract_google_news_publisher(title: str, entry: Any, fallback: str) -> tuple[str, str]:
    """Google News başlıklarındaki ' - Yayıncı' ekini ayırır."""
    source_obj = entry.get("source")
    publisher = ""
    if isinstance(source_obj, dict) and source_obj.get("title"):
        publisher = str(source_obj["title"]).strip()
    clean_title = title.strip()
    if " - " in clean_title:
        head, tail = clean_title.rsplit(" - ", 1)
        if len(tail) <= 45 and len(head) >= 18:
            if not publisher:
                publisher = tail.strip()
            clean_title = head.strip()
    return clean_title, publisher or fallback


def is_tech_relevant(title: str, summary: str = "") -> bool:
    blob = f" {title} {summary} ".lower()
    for kw in TECH_KEYWORDS:
        if len(kw) <= 3:
            if re.search(rf"\b{re.escape(kw.strip())}\b", blob):
                return True
        else:
            if kw in blob:
                return True
    return False


async def fetch_rss_source(client: httpx.AsyncClient, src: dict[str, Any]) -> list[RawArticle]:
    items: list[RawArticle] = []
    try:
        resp = await client.get(str(src["url"]), timeout=16.0, follow_redirects=True)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.text)
        cutoff = datetime.now(timezone.utc) - timedelta(days=5)
        max_items = int(src.get("max_items", 12))

        for entry in parsed.entries[: max_items * 2]:
            title = clean_html(entry.get("title", ""), max_len=240)
            url = (entry.get("link") or "").strip()
            if not title or not url:
                continue

            pub_dt = parse_entry_date(entry)
            if pub_dt < cutoff:
                continue

            publisher = str(src["name"])
            if str(src["id"]).startswith("google_news"):
                title, publisher = extract_google_news_publisher(title, entry, publisher)

            raw_summary = entry.get("summary") or entry.get("description") or ""
            summary = clean_html(raw_summary, max_len=360)
            if summary.lower().startswith(title.lower()[:40]):
                summary = ""

            # Google News veya genel teknoloji kaynakları için yazılım/AI filtresi
            if src["id"] in {"arstechnica_tech", "dev_to_top"} and not is_tech_relevant(title, summary):
                continue

            items.append(
                RawArticle(
                    title=title,
                    url=url,
                    summary=summary,
                    source_id=str(src["id"]),
                    source_name=str(src["name"]),
                    publisher_name=publisher,
                    tier=str(src["tier"]),
                    weight=float(src["weight"]),
                    category_hint=str(src["category_hint"]),
                    published_at=pub_dt,
                )
            )
            if len(items) >= max_items:
                break
    except Exception as exc:
        logger.warning("RSS kaynağı alınamadı (%s): %s", src.get("name"), exc)
    return items


async def fetch_hacker_news(client: httpx.AsyncClient, src: dict[str, Any]) -> list[RawArticle]:
    items: list[RawArticle] = []
    base = str(src["url"]).rstrip("/")
    max_items = int(src.get("max_items", 18))
    try:
        resp = await client.get(f"{base}/topstories.json", timeout=12.0)
        resp.raise_for_status()
        story_ids = resp.json()[:55]

        sem = asyncio.Semaphore(10)

        async def fetch_one(sid: int) -> dict[str, Any] | None:
            async with sem:
                try:
                    r = await client.get(f"{base}/item/{sid}.json", timeout=8.0)
                    if r.status_code == 200:
                        return r.json()
                except Exception:
                    return None
            return None

        stories = await asyncio.gather(*(fetch_one(sid) for sid in story_ids))
        cutoff = datetime.now(timezone.utc) - timedelta(days=3)

        for st in stories:
            if not st or st.get("type") != "story" or st.get("dead") or st.get("deleted"):
                continue
            title = clean_html(st.get("title", ""), max_len=240)
            url = st.get("url") or f"https://news.ycombinator.com/item?id={st.get('id')}"
            score = int(st.get("score") or 0)
            if score < 45 or not title:
                continue
            if not is_tech_relevant(title):
                continue
            ts = st.get("time")
            pub_dt = datetime.fromtimestamp(ts, tz=timezone.utc) if ts else datetime.now(timezone.utc)
            if pub_dt < cutoff:
                continue

            domain = urlparse(url).netloc.replace("www.", "")
            publisher = f"Hacker News ({domain})" if domain and "ycombinator" not in domain else "Hacker News"
            items.append(
                RawArticle(
                    title=title,
                    url=url,
                    summary=f"Hacker News topluluğunda {score} puan ve {st.get('descendants', 0)} yorum aldı.",
                    source_id=str(src["id"]),
                    source_name="Hacker News",
                    publisher_name=publisher,
                    tier=str(src["tier"]),
                    weight=float(src["weight"]),
                    category_hint=str(src["category_hint"]),
                    published_at=pub_dt,
                    hn_score=score,
                    extra={"hn_comments": int(st.get("descendants") or 0)},
                )
            )
            if len(items) >= max_items:
                break
    except Exception as exc:
        logger.warning("Hacker News alınamadı: %s", exc)
    return items


async def fetch_all_sources() -> list[RawArticle]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/xml, application/json, text/xml;q=0.9"}
    async with httpx.AsyncClient(headers=headers, http2=False) as client:
        tasks = []
        for src in NEWS_SOURCES:
            if src["type"] == "hackernews":
                tasks.append(fetch_hacker_news(client, src))
            else:
                tasks.append(fetch_rss_source(client, src))
        batches = await asyncio.gather(*tasks, return_exceptions=True)

    all_items: list[RawArticle] = []
    for batch in batches:
        if isinstance(batch, list):
            all_items.extend(batch)

    logger.info("Toplam %d ham haber öğesi çekildi.", len(all_items))
    return all_items
