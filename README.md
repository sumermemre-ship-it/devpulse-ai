<div align="center">

<img src="frontend/icons/icon-192.png" alt="DevPulse AI Logo" width="96" height="96" />

# DevPulse AI

**Doğrulanmış Yapay Zeka & Programlama Haberleri — iOS PWA & Web Push Bildirim Uygulaması**

*13 güvenilir teknoloji kaynağını tarar, çoklu kaynak çapraz kontrolü + Gemini AI ile doğrular ve önemli gelişmeleri Türkçe özetle doğrudan iPhone kilit ekranına gönderir.*

<p>
  <a href="https://devpulse-ai-ywzw.onrender.com"><img src="https://img.shields.io/badge/Canlı_Demo-devpulse--ai-059669?style=for-the-badge&logo=render&logoColor=white" alt="Canlı Demo" /></a>
  <img src="https://img.shields.io/badge/Python-3.12+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Gemini_AI-Fact--Check-4285F4?style=for-the-badge&logo=googlegemini&logoColor=white" alt="Gemini AI" />
  <img src="https://img.shields.io/badge/iOS_16.4+-Web_Push_PWA-000000?style=for-the-badge&logo=apple&logoColor=white" alt="iOS PWA" />
</p>

<br />

<img src="docs/preview-mobile.png" alt="DevPulse AI iOS PWA Arayüz Önizlemesi" width="320" />

</div>

---

## Neden Bu Proje?

Yapay zeka ve yazılım dünyasında her gün yüzlerce haber ve söylenti dolaşıyor. **DevPulse AI**, gürültüyü ve clickbait başlıkları filtreleyip yalnızca **doğrulanmış ve gerçekten önemli** teknik gelişmeleri doğrudan telefonuna ulaştırmak için geliştirildi.

- **Mac veya Apple Developer hesabı (\$99/yıl) gerektirmez:** Windows üzerinde geliştirilip iOS 16.4+ **Progressive Web App (PWA)** ve **Apple Web Push (VAPID ES256)** standartlarıyla gerçek iPhone kilit ekranı bildirimleri gönderir.
- **Sıfır aylık maliyetle 7/24 çalışır:** Render.com + GitHub Actions Keep-Alive + Gemini API Free Tier kombinasyonuyla bilgisayar kapalıyken bile kesintisiz tarama ve bildirim sağlar.

---

## Sistem Mimarisi

```mermaid
flowchart LR
    A["13 Haber Kaynağı<br/>Google News · Hacker News<br/>OpenAI · Google AI · GitHub<br/>Hugging Face · TechCrunch"] --> B["fetcher.py<br/>Asenkron Toplama"]
    B --> C["verifier.py<br/>Kümeleme & Güven Skoru"]
    C <--> D["Google Gemini API<br/>Fact-Check & Türkçe Özet"]
    C --> E[("SQLite DB<br/>Haberler & Abonelikler")]
    E --> F["push_service.py<br/>VAPID ES256 & Kural Süzgeci"]
    F --> G["Apple Web Push<br/>web.push.apple.com"]
    G --> H["iPhone PWA (sw.js)<br/>Kilit Ekranı Bildirimi"]
    I["GitHub Actions<br/>10 dk Keep-Alive"] -.-> B
```

---

## Öne Çıkan Özellikler

### 1. 3 Aşamalı Doğrulama Motoru
1. **Konu Kümeleme & Tekilleştirme:** URL normalizasyonu + Jaccard kelime benzerliği + teknoloji varlık eşleştirme (`OpenAI`, `Gemini`, `Claude`, `Rust`, `Python`, `Kubernetes` vb.) ile aynı haberi işleyen farklı kaynakları tek kümede toplar.
2. **Çoklu Kaynak Güven Skoru & Clickbait Filtresi:**
   - Resmi birincil kaynaklar (`OpenAI`, `Google AI`, `Hugging Face`, `GitHub Blog`) yüksek güven katsayısı alır.
   - Birden fazla bağımsız kaynakta teyit edilen ve Hacker News topluluğunda öne çıkan gelişmeler ek puan kazanır; clickbait başlıklar cezalandırılır.
3. **Gemini AI Fact-Check & Türkçe Özetleme:** Yapısal JSON çıktısıyla haberlerin doğruluk ve önem skorlarını değerlendirir, akıcı Türkçe başlık, 2–3 cümle özet, **Doğrulama Raporu** ve kilit ekranına uygun kısa bildirim metni üretir. *(API anahtarı olmadan da kural tabanlı doğrulama modunda çalışır.)*

### 2. Akıllı iPhone Bildirim Süzgeci
- **Özelleştirilebilir Eşikler:** Minimum doğrulama skoru (varsayılan `%72`) ve önem skoru (`%65`).
- **Gürültü Kontrolü:** Günlük bildirim limiti (varsayılan `8`), kategori seçimi ve Türkiye saatine (`Europe/Istanbul`) göre sessiz saatler (`23:30 – 08:00`).
- **Otomatik Abonelik Senkronizasyonu:** Uygulama iPhone'da her açıldığında Push aboneliğini sunucuyla sessizce senkronize eder.

### 3. iOS Odaklı Koyu Cam (Glassmorphism) Arayüz
- Dynamic Island / Safe Area uyumlu 4 sekmeli alt menü (**Akış**, **Bildirimler**, **Kayıtlılar**, **Ayarlar**).
- Her haberde açılır **Doğrulama Raporu** çekmecesi (doğrulayan tüm kaynak linkleri, güven skoru göstergesi, cihaza manuel bildirim gönderme ve paylaşım).

---

## Teknoloji Yığını

| Katman | Teknoloji |
| :--- | :--- |
| **Backend & API** | Python 3.12+, FastAPI, Uvicorn, Pydantic |
| **Asenkron Veri Toplama** | `httpx`, `feedparser`, `BeautifulSoup4` |
| **Yapay Zeka Doğrulama** | Google Gemini API (`gemini-2.5-flash` · Structured JSON) |
| **iOS Web Push** | `pywebpush`, `py-vapid`, `cryptography` (ECDSA P-256 / RFC 8291) |
| **Zamanlayıcı & Depolama** | `APScheduler` (`AsyncIOScheduler`), SQLite (WAL modu) |
| **Frontend (iOS PWA)** | Vanilla HTML5 / CSS3 / JS, Service Worker (`sw.js`), Web App Manifest |
| **Bulut & Otomasyon** | Render.com (`render.yaml`), Docker, GitHub Actions (7/24 Keep-Alive) |

---

## Proje Yapısı

```text
devpulse-ai/
├── backend/
│   ├── config.py          # 13 haber kaynağı, güven ağırlıkları ve varsayılan ayarlar
│   ├── database.py        # SQLite şeması ve thread-safe CRUD katmanı
│   ├── fetcher.py         # Asenkron RSS & Hacker News toplayıcı
│   ├── verifier.py        # Kümeleme, çapraz doğrulama, clickbait filtresi & Gemini AI
│   ├── push_service.py    # VAPID anahtar yönetimi, iOS Web Push & sessiz saatler
│   ├── pipeline.py        # Tarama → Doğrulama → Kayıt → Bildirim orkestrasyonu
│   └── main.py            # FastAPI uygulaması, REST API ve APScheduler
├── frontend/
│   ├── index.html         # iOS PWA kabuğu ve 4 sekmeli arayüz
│   ├── styles.css         # Apple HIG esintili koyu cam tasarım
│   ├── app.js             # API istemcisi, Push abonelik ve otomatik senkronizasyon
│   ├── sw.js              # Service Worker (push bildirimi ve derin bağlantı)
│   ├── manifest.json      # Standalone PWA kurulum manifesti
│   └── icons/             # Özel oluşturulmuş 180 / 192 / 512 px iOS ikonları
├── .github/workflows/
│   └── keepalive.yml      # 10 dakikalık ücretsiz 7/24 sunucu sağlık kontrolü
├── scripts/
│   └── generate_icons.py  # Saf Python anti-aliased PNG ikon üretici
├── tests/
│   └── test_core.py       # DB, VAPID, kümeleme, doğrulama ve sessiz saat testleri
├── Dockerfile
├── render.yaml
└── requirements.txt
```

---

## Yerel Kurulum ve Çalıştırma

```bash
git clone https://github.com/sumermemre-ship-it/devpulse-ai.git
cd devpulse-ai

python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env  # İsteğe bağlı: GEMINI_API_KEY ekleyin

uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Tarayıcıda `http://localhost:8000` adresini açın.

### Testleri Çalıştırma

```bash
python tests/test_core.py
```

---

## Bulut Yayını & iPhone Kurulumu

1. **Render.com Blueprint:** Depoyu [Render.com](https://render.com) → **New + → Blueprint** ile bağlayın (`render.yaml` otomatik algılanır).
2. **Ortam Değişkenleri:** `GEMINI_API_KEY`, `VAPID_PUBLIC_KEY` ve `VAPID_PRIVATE_KEY` değerlerini ekleyin.
3. **iPhone'a Kurulum (iOS 16.4+):**
   - HTTPS adresini iPhone **Safari** ile açın.
   - **Paylaş (↑) → Ana Ekrana Ekle** adımıyla ana ekrana kurun.
   - Ana ekrandaki **DevPulse AI** ikonundan açıp **Bildirimler → Bildirimleri Aktifleştir** diyerek iOS bildirim iznini onaylayın.
