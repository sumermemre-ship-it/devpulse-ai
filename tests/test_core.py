"""Core automated tests for DevPulse AI (clustering, verification, VAPID, DB, API)."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from backend import database as db
from backend.fetcher import RawArticle
from backend.push_service import ensure_vapid_keys, is_in_quiet_hours
from backend.verifier import cluster_articles, verify_clusters


def test_vapid_generation() -> None:
    keys = ensure_vapid_keys()
    assert keys["public_key"] and len(keys["public_key"]) >= 80
    assert keys["private_key"]
    print("[OK] VAPID ECDSA P-256 keys generated:", keys["public_key"][:24] + "...")


def test_clustering_and_verification() -> None:
    now = datetime.now(timezone.utc)
    samples = [
        RawArticle(
            title="OpenAI releases new reasoning model for software engineering",
            url="https://openai.com/news/new-reasoning-model",
            summary="OpenAI announced a major update to its reasoning model for developers.",
            source_id="openai_blog",
            source_name="OpenAI News",
            publisher_name="OpenAI News",
            tier="official",
            weight=1.0,
            category_hint="ai",
            published_at=now,
        ),
        RawArticle(
            title="OpenAI releases new reasoning model aimed at software engineering teams",
            url="https://techcrunch.com/2026/openai-reasoning-model",
            summary="TechCrunch confirms OpenAI launched a coding-focused reasoning model today.",
            source_id="techcrunch_ai",
            source_name="TechCrunch AI",
            publisher_name="TechCrunch",
            tier="tier1_media",
            weight=0.86,
            category_hint="ai",
            published_at=now,
        ),
        RawArticle(
            title="You won't believe this shocking secret trick that killed Python forever!",
            url="https://randomblog.example/clickbait",
            summary="Clickbait rumor.",
            source_id="dev_to_top",
            source_name="DEV Community",
            publisher_name="RandomBlog",
            tier="community_curated",
            weight=0.70,
            category_hint="programming",
            published_at=now,
        ),
    ]

    clusters = cluster_articles(samples)
    assert len(clusters) == 2, f"Expected 2 clusters, got {len(clusters)}"
    verified = asyncio.run(verify_clusters(clusters, api_key=""))
    top = verified[0]
    clickbait = verified[1]

    assert top["verification_status"] == "verified"
    assert top["verification_score"] >= 85
    assert len(top["sources"]) == 2
    assert clickbait["verification_score"] < 55
    print(
        f"[OK] Clustering & Verification passed: top={top['verification_score']}% ({len(top['sources'])} sources), "
        f"clickbait={clickbait['verification_score']}%"
    )


def test_quiet_hours() -> None:
    settings = {
        "quiet_hours_enabled": True,
        "quiet_hours_start": "23:30",
        "quiet_hours_end": "08:00",
        "timezone": "Europe/Istanbul",
    }
    # 21:00 UTC == 00:00 Istanbul (quiet)
    assert is_in_quiet_hours(settings, datetime(2026, 12, 4, 21, 0, tzinfo=timezone.utc)) is True
    # 10:00 UTC == 13:00 Istanbul (active)
    assert is_in_quiet_hours(settings, datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)) is False
    print("[OK] Quiet hours (Europe/Istanbul) passed")


def test_db_roundtrip() -> None:
    db.init_db()
    settings = db.get_settings()
    assert "min_verification_score" in settings
    print("[OK] SQLite database initialized and settings loaded")


if __name__ == "__main__":
    test_db_roundtrip()
    test_vapid_generation()
    test_clustering_and_verification()
    test_quiet_hours()
    print("ALL CORE TESTS PASSED!")
