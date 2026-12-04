from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
if not DATA_DIR.is_absolute():
    DATA_DIR = BASE_DIR / DATA_DIR
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "devpulse.db"
VAPID_PATH = DATA_DIR / "vapid.json"
FRONTEND_DIR = BASE_DIR / "frontend"

ENV_GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
ENV_GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
VAPID_CLAIMS_EMAIL = os.getenv("VAPID_CLAIMS_EMAIL", "mailto:notifications@devpulse-ai.app").strip()
ENV_VAPID_PUBLIC_KEY = os.getenv("VAPID_PUBLIC_KEY", "").strip()
ENV_VAPID_PRIVATE_KEY = os.getenv("VAPID_PRIVATE_KEY", "").strip()

DEFAULT_SETTINGS: dict[str, object] = {
    "gemini_api_key": ENV_GEMINI_API_KEY,
    "gemini_model": ENV_GEMINI_MODEL,
    "scan_interval_minutes": int(os.getenv("SCAN_INTERVAL_MINUTES", "30")),
    "min_verification_score": 72,
    "min_importance_score": 65,
    "daily_notification_limit": 8,
    "quiet_hours_enabled": True,
    "quiet_hours_start": "23:30",
    "quiet_hours_end": "08:00",
    "timezone": "Europe/Istanbul",
    "categories": ["ai", "programming", "tools", "research", "security"],
    "notifications_enabled": True,
}

# Güven katmanları:
# official (1.0): Resmi şirket/proje blogları ve doğrudan duyurular
# tier1_media (0.86): Köklü ve editoryal denetimli teknoloji yayınları
# community_curated (0.82): Geliştirici topluluğu tarafından oylanmış yüksek kaliteli kaynaklar
# aggregator (0.72): Google News gibi haber toplayıcılar (çapraz doğrulama için ideal)
NEWS_SOURCES: list[dict[str, object]] = [
    {
        "id": "google_news_ai",
        "name": "Google News (AI)",
        "type": "rss",
        "url": "https://news.google.com/rss/search?q=(%22artificial+intelligence%22+OR+OpenAI+OR+Anthropic+OR+Gemini+OR+LLM+OR+DeepSeek)+when:2d&hl=en-US&gl=US&ceid=US:en",
        "tier": "aggregator",
        "weight": 0.74,
        "category_hint": "ai",
        "max_items": 15,
    },
    {
        "id": "google_news_prog",
        "name": "Google News (Programming)",
        "type": "rss",
        "url": "https://news.google.com/rss/search?q=(programming+OR+%22software+engineering%22+OR+Python+OR+TypeScript+OR+Rust+OR+GitHub)+when:2d&hl=en-US&gl=US&ceid=US:en",
        "tier": "aggregator",
        "weight": 0.74,
        "category_hint": "programming",
        "max_items": 12,
    },
    {
        "id": "google_news_tr_ai",
        "name": "Google News TR (YZ & Yazılım)",
        "type": "rss",
        "url": "https://news.google.com/rss/search?q=(%22yapay+zeka%22+OR+%22programlama%22+OR+%22yaz%C4%B1l%C4%B1m%22+OR+OpenAI+OR+Gemini)+when:2d&hl=tr&gl=TR&ceid=TR:tr",
        "tier": "aggregator",
        "weight": 0.72,
        "category_hint": "ai",
        "max_items": 10,
    },
    {
        "id": "hacker_news",
        "name": "Hacker News",
        "type": "hackernews",
        "url": "https://hacker-news.firebaseio.com/v0",
        "tier": "community_curated",
        "weight": 0.84,
        "category_hint": "programming",
        "max_items": 18,
    },
    {
        "id": "openai_blog",
        "name": "OpenAI News",
        "type": "rss",
        "url": "https://openai.com/news/rss.xml",
        "tier": "official",
        "weight": 1.0,
        "category_hint": "ai",
        "max_items": 6,
    },
    {
        "id": "google_ai_blog",
        "name": "Google AI Blog",
        "type": "rss",
        "url": "https://blog.google/technology/ai/rss/",
        "tier": "official",
        "weight": 1.0,
        "category_hint": "ai",
        "max_items": 6,
    },
    {
        "id": "huggingface_blog",
        "name": "Hugging Face Blog",
        "type": "rss",
        "url": "https://huggingface.co/blog/feed.xml",
        "tier": "official",
        "weight": 0.96,
        "category_hint": "research",
        "max_items": 6,
    },
    {
        "id": "github_blog",
        "name": "GitHub Blog",
        "type": "rss",
        "url": "https://github.blog/feed/",
        "tier": "official",
        "weight": 0.96,
        "category_hint": "programming",
        "max_items": 6,
    },
    {
        "id": "techcrunch_ai",
        "name": "TechCrunch AI",
        "type": "rss",
        "url": "https://techcrunch.com/category/artificial-intelligence/feed/",
        "tier": "tier1_media",
        "weight": 0.86,
        "category_hint": "ai",
        "max_items": 10,
    },
    {
        "id": "theverge_ai",
        "name": "The Verge AI",
        "type": "rss",
        "url": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
        "tier": "tier1_media",
        "weight": 0.85,
        "category_hint": "ai",
        "max_items": 8,
    },
    {
        "id": "arstechnica_tech",
        "name": "Ars Technica",
        "type": "rss",
        "url": "https://feeds.arstechnica.com/arstechnica/technology-lab",
        "tier": "tier1_media",
        "weight": 0.88,
        "category_hint": "programming",
        "max_items": 8,
    },
    {
        "id": "mit_tech_review",
        "name": "MIT Technology Review",
        "type": "rss",
        "url": "https://www.technologyreview.com/topic/artificial-intelligence/feed",
        "tier": "tier1_media",
        "weight": 0.92,
        "category_hint": "research",
        "max_items": 6,
    },
    {
        "id": "dev_to_top",
        "name": "DEV Community",
        "type": "rss",
        "url": "https://dev.to/feed/tag/ai",
        "tier": "community_curated",
        "weight": 0.76,
        "category_hint": "tools",
        "max_items": 6,
    },
]
