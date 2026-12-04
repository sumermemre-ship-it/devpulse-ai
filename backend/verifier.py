from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from backend.fetcher import RawArticle

logger = logging.getLogger("devpulse.verifier")

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "over", "after",
    "about", "your", "have", "will", "just", "more", "than", "what", "when", "how",
    "why", "new", "now", "its", "are", "was", "has", "can", "you", "our", "out",
    "all", "not", "but", "says", "said", "using", "uses", "make", "makes", "first",
    "ve", "ile", "için", "bir", "bu", "daha", "yeni", "nasıl", "göre", "sonra",
}

CLICKBAIT_PATTERNS = [
    r"\byou won'?t believe\b",
    r"\bshocking\b",
    r"\bis dead\b",
    r"\bkilled forever\b",
    r"\bsecret trick\b",
    r"\bmind[- ]blowing\b",
    r"\binsane\b",
    r"\bşok\b",
    r"\binanamayacaksınız\b",
    r"\byıkıldı\b",
]

KNOWN_ENTITIES = {
    "openai", "chatgpt", "gpt-5", "gpt-4", "sora", "codex",
    "google", "deepmind", "gemini", "gemma", "android", "chrome",
    "anthropic", "claude", "meta", "llama", "microsoft", "copilot", "azure", "github",
    "apple", "swift", "xcode", "nvidia", "cuda", "deepseek", "mistral", "qwen",
    "huggingface", "xai", "grok", "perplexity", "cursor", "vercel", "cloudflare",
    "python", "rust", "typescript", "javascript", "react", "nextjs", "vue", "golang",
    "kubernetes", "docker", "linux", "postgres", "sqlite", "wasm", "webassembly",
}

TIER1_PUBLISHERS = {
    "reuters", "bloomberg", "associated press", "ap news", "financial times",
    "techcrunch", "the verge", "ars technica", "wired", "mit technology review",
    "the information", "cnbc", "zdnet", "venturebeat", "infoq", "ieee spectrum",
    "nature", "science", "github", "openai", "google", "anthropic", "meta",
    "microsoft", "nvidia", "hugging face", "cloudflare", "aws",
}


@dataclass
class StoryCluster:
    cluster_hash: str
    representative: RawArticle
    articles: list[RawArticle]
    tokens: set[str]
    entities: set[str]
    heuristic_verification_score: int = 0
    heuristic_importance_score: int = 0
    unique_publishers: list[str] | None = None


def normalize_url(url: str) -> str:
    try:
        p = urlparse(url.strip())
        host = p.netloc.lower().replace("www.", "")
        path = p.path.rstrip("/")
        return f"{host}{path}"
    except Exception:
        return url.strip().lower()


def tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9çğıöşü\+\#\.\-]{2,}", text.lower())
    return {w.strip(".-") for w in words if len(w.strip(".-")) >= 3 and w not in STOPWORDS}


def extract_entities(text: str) -> set[str]:
    low = text.lower()
    found = set()
    for ent in KNOWN_ENTITIES:
        if re.search(rf"\b{re.escape(ent)}\b", low):
            found.add(ent)
    return found


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def infer_category(text: str, hint: str = "ai") -> str:
    low = text.lower()
    if any(k in low for k in ("cve-", "vulnerability", "zero-day", "exploit", "ransomware", "security", "breach", "güvenlik")):
        return "security"
    if any(k in low for k in ("arxiv", "paper", "benchmark", "research", "breakthrough", "dataset", "weights", "araştırma")):
        return "research"
    if any(k in low for k in ("ide", "editor", "cli", "plugin", "cursor", "copilot", "sdk", "extension", "workflow", "tool")):
        return "tools"
    if any(k in low for k in ("python", "rust", "typescript", "javascript", "react", "linux", "kernel", "compiler", "database", "postgres", "sqlite", "github", "docker", "kubernetes", "swift", "golang", "programlama", "yazılım")):
        if not any(k in low for k in ("openai", "gemini", "claude", "llm", "chatgpt", "anthropic", "yapay zeka")):
            return "programming"
    return hint if hint in {"ai", "programming", "tools", "research", "security"} else "ai"


def cluster_articles(raw_articles: list[RawArticle]) -> list[StoryCluster]:
    # Önce resmi ve yüksek kaliteli kaynakları öne al
    sorted_items = sorted(
        raw_articles,
        key=lambda a: (a.weight, a.hn_score, a.published_at.timestamp()),
        reverse=True,
    )

    clusters: list[StoryCluster] = []
    seen_urls: set[str] = set()

    for item in sorted_items:
        norm_url = normalize_url(item.url)
        if norm_url in seen_urls:
            continue
        seen_urls.add(norm_url)

        tokens = tokenize(item.title)
        entities = extract_entities(item.title)
        matched_cluster: StoryCluster | None = None

        for cl in clusters:
            sim = jaccard(tokens, cl.tokens)
            shared_entities = entities & cl.entities
            # Güçlü kelime benzerliği veya ortak marka + anlamlı başlık örtüşmesi
            if sim >= 0.40 or (len(shared_entities) >= 1 and sim >= 0.26 and len(tokens & cl.tokens) >= 3):
                matched_cluster = cl
                break

        if matched_cluster:
            matched_cluster.articles.append(item)
            matched_cluster.tokens |= tokens
            matched_cluster.entities |= entities
        else:
            rep_key = " ".join(sorted(list(tokens))[:8]) or norm_url
            c_hash = hashlib.sha256(rep_key.encode("utf-8")).hexdigest()[:20]
            clusters.append(
                StoryCluster(
                    cluster_hash=c_hash,
                    representative=item,
                    articles=[item],
                    tokens=set(tokens),
                    entities=set(entities),
                )
            )

    for cl in clusters:
        _score_cluster_heuristically(cl)

    # En yüksek potansiyelli kümeleri öne sırala
    clusters.sort(
        key=lambda c: (
            c.heuristic_verification_score * 0.6 + c.heuristic_importance_score * 0.4,
            c.representative.published_at.timestamp(),
        ),
        reverse=True,
    )
    return clusters


def _score_cluster_heuristically(cl: StoryCluster) -> None:
    publishers = []
    seen_pub = set()
    has_official = False
    has_tier1 = False
    max_hn = 0

    for a in cl.articles:
        pub_key = a.publisher_name.lower().strip()
        if pub_key not in seen_pub:
            seen_pub.add(pub_key)
            publishers.append(a.publisher_name)
        if a.tier == "official":
            has_official = True
        if a.tier == "tier1_media" or any(t in pub_key for t in TIER1_PUBLISHERS):
            has_tier1 = True
        if a.hn_score > max_hn:
            max_hn = a.hn_score

    cl.unique_publishers = publishers
    pub_count = len(publishers)

    # Doğrulama taban puanı
    v_score = 46
    if has_official:
        v_score += 42
    elif has_tier1:
        v_score += 24
    else:
        v_score += 12

    if pub_count >= 4:
        v_score += 24
    elif pub_count == 3:
        v_score += 19
    elif pub_count == 2:
        v_score += 13

    if max_hn >= 250:
        v_score += 14
    elif max_hn >= 120:
        v_score += 9
    elif max_hn >= 60:
        v_score += 4

    # Clickbait cezası
    rep_title = cl.representative.title.lower()
    if any(re.search(pat, rep_title) for pat in CLICKBAIT_PATTERNS):
        v_score -= 18

    if "?" in cl.representative.title and pub_count == 1 and not has_official:
        v_score -= 6

    v_score = max(20, min(98, v_score))

    # Önem skoru
    i_score = 52
    if has_official:
        i_score += 24
    if pub_count >= 3:
        i_score += 20
    elif pub_count == 2:
        i_score += 11
    if max_hn >= 250:
        i_score += 18
    elif max_hn >= 120:
        i_score += 10
    if len(cl.entities) >= 2:
        i_score += 8
    elif len(cl.entities) == 1:
        i_score += 4

    if any(w in rep_title for w in ("release", "launches", "announcing", "introducing", "open-source", "open source", "v2", "v3", "model", "security", "zero-day", "duyurdu", "yayınlandı")):
        i_score += 9

    i_score = max(25, min(99, i_score))

    cl.heuristic_verification_score = v_score
    cl.heuristic_importance_score = i_score


def _build_sources_payload(cl: StoryCluster) -> list[dict[str, Any]]:
    seen = set()
    sources = []
    for a in cl.articles:
        key = a.url
        if key in seen:
            continue
        seen.add(key)
        sources.append(
            {
                "name": a.publisher_name,
                "feed": a.source_name,
                "tier": a.tier,
                "url": a.url,
                "published_at": a.published_at.isoformat(),
                "hn_score": a.hn_score,
            }
        )
    return sources


def _fallback_verify(cl: StoryCluster) -> dict[str, Any]:
    rep = cl.representative
    sources = _build_sources_payload(cl)
    pub_count = len(cl.unique_publishers or [])
    has_official = any(a.tier == "official" for a in cl.articles)
    max_hn = max((a.hn_score for a in cl.articles), default=0)

    v_score = cl.heuristic_verification_score
    i_score = cl.heuristic_importance_score

    if v_score >= 72:
        status = "verified"
    elif v_score >= 55:
        status = "developing"
    else:
        status = "unverified"

    reasons = []
    if has_official:
        reasons.append(f"Resmi birincil kaynak ({rep.publisher_name}) tarafından duyuruldu")
    if pub_count >= 2:
        reasons.append(f"{pub_count} bağımsız kaynak tarafından çapraz doğrulandı")
    if max_hn >= 100:
        reasons.append(f"Hacker News geliştirici topluluğunda {max_hn} puanla öne çıktı")
    if not reasons:
        reasons.append(f"Tek kaynak ({rep.publisher_name}) — ek kaynaklarla doğrulama bekleniyor")

    note_tr = ". ".join(reasons) + "."
    summary_tr = rep.summary or f"{rep.publisher_name} kaynağında yayınlanan güncel yazılım/yapay zeka gelişmesi."
    if len(summary_tr) < 25:
        summary_tr = f"{rep.title} — {rep.publisher_name} kaynağından derlendi."

    push_text = rep.title if len(rep.title) <= 125 else rep.title[:122] + "…"
    category = infer_category(f"{rep.title} {rep.summary}", rep.category_hint)
    tags = sorted(list(cl.entities))[:4] or [category.upper()]

    return {
        "cluster_hash": cl.cluster_hash,
        "title_tr": rep.title,
        "title_orig": rep.title,
        "summary_tr": summary_tr,
        "push_text": push_text,
        "category": category,
        "verification_score": v_score,
        "importance_score": i_score,
        "verification_status": status,
        "verification_note_tr": note_tr,
        "sources": sources,
        "primary_url": rep.url,
        "tags": tags,
        "published_at": rep.published_at.isoformat(),
    }


async def _verify_batch_with_gemini(
    clusters: list[StoryCluster],
    api_key: str,
    model: str,
) -> dict[str, dict[str, Any]]:
    """Birden fazla haber kümesini tek bir yapısal JSON Gemini çağrısıyla doğrular ve Türkçeye özetler."""
    if not clusters or not api_key:
        return {}

    payload_items = []
    for idx, cl in enumerate(clusters):
        sources_brief = [
            {
                "publisher": a.publisher_name,
                "tier": a.tier,
                "title": a.title,
                "snippet": a.summary[:240],
                "hn_score": a.hn_score,
            }
            for a in cl.articles[:4]
        ]
        payload_items.append(
            {
                "id": idx,
                "heuristic_verification": cl.heuristic_verification_score,
                "heuristic_importance": cl.heuristic_importance_score,
                "source_count": len(cl.unique_publishers or []),
                "sources": sources_brief,
            }
        )

    prompt = (
        "Sen kıdemli bir teknoloji gazetecisi, yazılım mühendisi ve haber doğrulama editörüsün.\n"
        "Aşağıda yapay zeka ve programlama dünyasından toplanmış haber kümeleri var.\n"
        "Her bir haber kümesini incele:\n"
        "1. Doğruluk analizi yap: Resmi kaynak mı, birden fazla bağımsız kaynakta geçiyor mu, yoksa söylenti/clickbait mi?\n"
        "2. verification_score (0-100): Resmi duyuru veya çoklu güvenilir kaynak ise 80-98; tek güvenilir medya 68-82; söylenti/clickbait <60.\n"
        "3. verification_status: score >= 72 ise 'verified', 55-71 ise 'developing', <55 ise 'unverified'.\n"
        "4. importance_score (0-100): Yazılım geliştiriciler ve yapay zeka takipçileri için etki derecesi.\n"
        "5. category: yalnızca şunlardan biri: 'ai', 'programming', 'tools', 'research', 'security'.\n"
        "6. title_tr: Akıcı, net, abartısız Türkçe haber başlığı (maks 95 karakter).\n"
        "7. summary_tr: Haberin ne olduğunu ve geliştiriciler için neden önemli olduğunu anlatan 2-3 cümlelik Türkçe özet.\n"
        "8. push_text: iPhone bildirim ekranı için çok net, tek cümlelik Türkçe bildirim metni (maks 130 karakter).\n"
        "9. verification_note_tr: Haberin neden doğrulandığını veya neden şüpheli olduğunu anlatan 1 cümlelik Türkçe doğrulama notu.\n"
        "10. tags: 2 ila 4 adet kısa etiket listesi (ör. ['OpenAI', 'LLM', 'API']).\n\n"
        "SADECE geçerli bir JSON dizisi döndür. Markdown kod bloğu veya açıklama ekleme.\n"
        "Her eleman şu anahtarları içermeli: id, verification_score, importance_score, verification_status, category, title_tr, summary_tr, push_text, verification_note_tr, tags.\n\n"
        f"HABER KÜMELERİ:\n{json.dumps(payload_items, ensure_ascii=False)}"
    )

    candidate_models = [model]
    if model != "gemini-2.5-flash":
        candidate_models.append("gemini-2.5-flash")
    if model != "gemini-2.0-flash":
        candidate_models.append("gemini-2.0-flash")

    async with httpx.AsyncClient(timeout=45.0) as client:
        for mdl in candidate_models:
            endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={api_key}"
            body = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.2,
                    "responseMimeType": "application/json",
                },
            }
            try:
                resp = await client.post(endpoint, json=body)
                if resp.status_code == 404:
                    logger.warning("Gemini modeli bulunamadı (%s), yedek model deneniyor.", mdl)
                    continue
                resp.raise_for_status()
                data = resp.json()
                text = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                    .strip()
                )
                if text.startswith("```"):
                    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S).strip()

                parsed = json.loads(text)
                if isinstance(parsed, dict) and "items" in parsed:
                    parsed = parsed["items"]
                if not isinstance(parsed, list):
                    continue

                out: dict[str, dict[str, Any]] = {}
                for row in parsed:
                    idx = row.get("id")
                    if isinstance(idx, int) and 0 <= idx < len(clusters):
                        out[clusters[idx].cluster_hash] = row
                logger.info("Gemini (%s) ile %d haber kümesi doğrulandı ve Türkçeleştirildi.", mdl, len(out))
                return out
            except Exception as exc:
                logger.warning("Gemini doğrulama hatası (%s): %s", mdl, exc)

    return {}


async def verify_clusters(
    clusters: list[StoryCluster],
    api_key: str = "",
    model: str = "gemini-2.5-flash",
    max_articles: int = 24,
) -> list[dict[str, Any]]:
    selected = clusters[:max_articles]
    gemini_map: dict[str, dict[str, Any]] = {}

    if api_key.strip():
        # 12'şerli gruplar halinde doğrulama yap
        for start in range(0, len(selected), 12):
            batch = selected[start : start + 12]
            part = await _verify_batch_with_gemini(batch, api_key.strip(), model)
            gemini_map.update(part)

    verified_results: list[dict[str, Any]] = []
    for cl in selected:
        base = _fallback_verify(cl)
        ai_row = gemini_map.get(cl.cluster_hash)
        if ai_row:
            v_score = max(0, min(100, int(ai_row.get("verification_score", base["verification_score"]))))
            i_score = max(0, min(100, int(ai_row.get("importance_score", base["importance_score"]))))
            status = str(ai_row.get("verification_status", "")).lower()
            if status not in {"verified", "developing", "unverified"}:
                status = "verified" if v_score >= 72 else ("developing" if v_score >= 55 else "unverified")
            cat = str(ai_row.get("category", base["category"])).lower()
            if cat not in {"ai", "programming", "tools", "research", "security"}:
                cat = base["category"]

            tags = ai_row.get("tags")
            if not isinstance(tags, list) or not tags:
                tags = base["tags"]

            base.update(
                {
                    "title_tr": str(ai_row.get("title_tr") or base["title_tr"]).strip()[:140],
                    "summary_tr": str(ai_row.get("summary_tr") or base["summary_tr"]).strip(),
                    "push_text": str(ai_row.get("push_text") or base["push_text"]).strip()[:150],
                    "category": cat,
                    "verification_score": v_score,
                    "importance_score": i_score,
                    "verification_status": status,
                    "verification_note_tr": str(ai_row.get("verification_note_tr") or base["verification_note_tr"]).strip(),
                    "tags": [str(t)[:24] for t in tags[:5]],
                }
            )
        verified_results.append(base)

    return verified_results
