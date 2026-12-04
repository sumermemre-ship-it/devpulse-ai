# DevPulse AI — Doğrulanmış Yapay Zeka & Programlama Haberleri (iOS PWA)

**DevPulse AI**, Google News, Hacker News ve resmi teknoloji/AI kaynaklarından (OpenAI, Google AI, Hugging Face, GitHub Blog, TechCrunch, The Verge, Ars Technica, MIT Tech Review vb.) güncel programlama ve yapay zeka haberlerini toplayıp çoklu kaynak çapraz kontrolü + Gemini AI ile doğrulayarak doğrudan **iPhone'una anlık bildirim** gönderen bir Progressive Web App (PWA) uygulamasıdır.

## Öne Çıkan Özellikler

- **iOS 16.4+ Gerçek Push Bildirimleri:** Mac veya Apple Developer hesabı gerektirmez. Safari → **Ana Ekrana Ekle** ile native uygulama gibi kurulur ve Apple Web Push (VAPID) üzerinden bildirim alır.
- **Çoklu Kaynak Doğrulama Motoru:**
  1. 13 farklı güvenilir kaynak taranır (Google News TR/EN, Hacker News, OpenAI, Google AI, Hugging Face, GitHub, TechCrunch, The Verge, Ars Technica, MIT Tech Review, DEV Community).
  2. Aynı haberi işleyen kaynaklar otomatik olarak kümelenir ve çapraz doğrulama skoru hesaplanır (resmi kaynak bonusu + çoklu kaynak teyidi + clickbait cezası).
  3. **Gemini API** aktif edildiğinde haberler yapay zeka tarafından ayrıca fact-check analizinden geçirilir, Türkçe başlık/özet ve kısa iPhone bildirim metni üretilir.
- **Akıllı Bildirim Kontrolü:** Minimum doğrulama skoru, minimum önem skoru, günlük bildirim limiti, kategori filtresi ve Türkiye saati sessiz saatler (varsayılan `23:30 – 08:00`).

---

## 1. Yerel Çalıştırma (Windows)

`start.bat` dosyasına çift tıklayın veya PowerShell'de şu komutu çalıştırın:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Ardından tarayıcıda `http://localhost:8000` adresini açın.

---

## 2. Gemini API Anahtarı Ekleme (Önerilen)

1. [Google AI Studio](https://aistudio.google.com/apikey) adresinden ücretsiz Gemini API anahtarı alın.
2. Uygulama içindeki **Ayarlar** sekmesine girip anahtarı yapıştırın ve **Ayarları Kaydet** butonuna basın (veya `.env` dosyasına `GEMINI_API_KEY=...` ekleyin).

---

## 3. iPhone'a Kurulum ve Bildirimleri Açma

> **Önemli:** Apple iOS güvenliği gereği Web Push bildirimleri yalnızca **HTTPS** adreslerinde ve **Ana Ekrana Eklenmiş** PWA uygulamalarında çalışır.

### Seçenek A — 7/24 Ücretsiz Bulut Yayını (Önerilen · PC Kapalıyken de Bildirim Gelir)
Proje **Render.com** veya **Railway** için hazır (`render.yaml` ve `Dockerfile` dahil):
1. Bu klasörü GitHub'a yükleyin.
2. [Render.com](https://render.com) → **New +** → **Blueprint** (veya **Web Service**) ile depoyu bağlayın.
3. Environment Variables kısmına `GEMINI_API_KEY` değerini ekleyin.
4. Render size otomatik bir `https://devpulse-ai.onrender.com` adresi verir.

### Seçenek B — Yerel PC'den Hızlı iPhone Testi (HTTPS Tünel)
Bilgisayarınızda sunucu çalışırken geçici HTTPS adresi açmak için [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/) kullanabilirsiniz:

```powershell
cloudflared tunnel --url http://localhost:8000
```

Çıkan `https://xxxx.trycloudflare.com` adresini iPhone'da açın.

### iPhone Adımları
1. HTTPS adresini iPhone'da **Safari** ile açın.
2. Alt ortadaki **Paylaş (↑)** butonuna dokunun → **"Ana Ekrana Ekle"** deyin.
3. Ana ekrandaki **DevPulse AI** ikonundan uygulamayı açın.
4. **Bildirimler** sekmesine girip **"Bildirimleri Aktifleştir"** butonuna dokunun ve iOS iznini onaylayın.
5. **"Test Bildirimi Gönder"** ile ilk bildirimi anında telefonunuzda görün!
