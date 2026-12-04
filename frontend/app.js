(() => {
  const state = {
    view: "feed",
    category: "all",
    verifiedOnly: true,
    search: "",
    articles: [],
    swRegistration: null,
    pushSubscription: null,
    scanPollTimer: null,
  };

  const CAT_LABELS = {
    ai: "Yapay Zeka",
    programming: "Programlama",
    tools: "Araçlar",
    research: "Araştırma",
    security: "Güvenlik",
  };

  const TIER_LABELS = {
    official: "Resmi Kaynak",
    tier1_media: "Güvenilir Teknoloji Medyası",
    community_curated: "Geliştirici Topluluğu",
    aggregator: "Haber Toplayıcı",
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function showToast(msg, duration = 3200) {
    const el = $("#toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.add("hidden"), duration);
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function timeAgo(isoStr) {
    if (!isoStr) return "";
    const diffSec = Math.max(0, Math.floor((Date.now() - new Date(isoStr).getTime()) / 1000));
    if (diffSec < 60) return "Az önce";
    const mins = Math.floor(diffSec / 60);
    if (mins < 60) return `${mins} dk önce`;
    const hrs = Math.floor(mins / 60);
    if (hrs < 24) return `${hrs} sa önce`;
    const days = Math.floor(hrs / 24);
    return `${days} gün önce`;
  }

  function urlBase64ToUint8Array(base64String) {
    const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
    const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
    const rawData = atob(base64);
    const outputArray = new Uint8Array(rawData.length);
    for (let i = 0; i < rawData.length; ++i) {
      outputArray[i] = rawData.charCodeAt(i);
    }
    return outputArray;
  }

  async function api(path, options = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    if (!res.ok) {
      const txt = await res.text().catch(() => "");
      throw new Error(txt || `HTTP ${res.status}`);
    }
    return res.json();
  }

  function isIos() {
    return /iphone|ipad|ipod/i.test(navigator.userAgent);
  }

  function isStandalone() {
    return window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
  }

  function detectDeviceName() {
    const ua = navigator.userAgent;
    if (/iPhone/i.test(ua)) return isStandalone() ? "iPhone (Ana Ekran PWA)" : "iPhone (Safari)";
    if (/iPad/i.test(ua)) return "iPad PWA";
    if (/Android/i.test(ua)) return "Android Cihaz";
    if (/Windows/i.test(ua)) return "Windows Tarayıcı";
    if (/Mac/i.test(ua)) return "macOS Tarayıcı";
    return "Web Cihazı";
  }

  function setupIosInstallBanner() {
    if (isIos() && !isStandalone() && !localStorage.getItem("dismissed_ios_banner")) {
      $("#iosInstallBanner").classList.remove("hidden");
    }
    $("#dismissIosBanner").addEventListener("click", () => {
      $("#iosInstallBanner").classList.add("hidden");
      localStorage.setItem("dismissed_ios_banner", "1");
    });
  }

  // Navigation
  function switchView(viewName) {
    state.view = viewName;
    $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${viewName}`));
    $$(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.view === viewName));
    if (viewName === "bookmarks") loadBookmarks();
    if (viewName === "alerts") {
      refreshPushUI();
      loadNotificationLogs();
    }
    if (viewName === "settings") {
      loadSettings();
      loadSources();
    }
  }

  // Stats & Scan status
  async function loadStats() {
    try {
      const s = await api("/api/stats");
      $("#statVerified").textContent = s.verified_articles;
      $("#statSources").textContent = s.sources_count;
      $("#statAiMode").textContent = s.ai_verification_active ? "Gemini AI" : "Çoklu Kaynak";
      $("#statAiPill").classList.toggle("ai-on", !!s.ai_verification_active);

      updateScanBanner(s.scan_state);
      if (s.scan_state && s.scan_state.running) {
        startScanPolling();
      }
    } catch (err) {
      console.error("Stats yüklenemedi:", err);
    }
  }

  function updateScanBanner(scanState) {
    const banner = $("#scanBanner");
    const btn = $("#scanBtn");
    if (scanState && scanState.running) {
      banner.classList.remove("hidden");
      $("#scanBannerText").textContent = scanState.message || "Taranıyor...";
      btn.classList.add("spinning");
    } else {
      banner.classList.add("hidden");
      btn.classList.remove("spinning");
    }
  }

  function startScanPolling() {
    if (state.scanPollTimer) return;
    state.scanPollTimer = setInterval(async () => {
      try {
        const st = await api("/api/scan/status");
        updateScanBanner(st);
        if (!st.running) {
          clearInterval(state.scanPollTimer);
          state.scanPollTimer = null;
          await loadStats();
          await loadArticles();
          if (st.last_result && st.last_result.message) {
            showToast(st.last_result.message, 4200);
          }
        }
      } catch {
        clearInterval(state.scanPollTimer);
        state.scanPollTimer = null;
      }
    }, 1800);
  }

  async function triggerScan() {
    try {
      const res = await api("/api/scan", { method: "POST" });
      showToast(res.message || "Haber taraması başlatıldı...");
      updateScanBanner({ running: true, message: "Kaynaklar taranıyor..." });
      startScanPolling();
    } catch (err) {
      showToast("Tarama başlatılamadı: " + err.message);
    }
  }

  // Articles Rendering
  function renderArticleCard(art) {
    const statusLabel =
      art.verification_status === "verified"
        ? `✓ Doğrulandı · %${art.verification_score}`
        : art.verification_status === "developing"
        ? `◐ Gelişiyor · %${art.verification_score}`
        : `○ Teyitsiz · %${art.verification_score}`;

    const primarySource = (art.sources && art.sources[0] && art.sources[0].name) || "Kaynak";
    const catLabel = CAT_LABELS[art.category] || art.category;

    return `
      <article class="article-card" data-id="${art.id}">
        <div class="card-meta-top">
          <div class="meta-left">
            <span class="verif-badge ${escapeHtml(art.verification_status)}">${statusLabel}</span>
            <span class="cat-badge">${escapeHtml(catLabel)}</span>
          </div>
          <span class="time-label">${timeAgo(art.published_at)}</span>
        </div>
        <h3 class="article-title">${escapeHtml(art.title_tr)}</h3>
        <p class="article-summary">${escapeHtml(art.summary_tr)}</p>
        <div class="card-footer">
          <div class="source-chip">
            <span class="source-count-pill">${art.source_count} kaynak</span>
            <span>${escapeHtml(primarySource)}</span>
          </div>
          <div class="card-actions">
            <button class="mini-icon-btn js-bookmark ${art.is_bookmarked ? "bookmarked" : ""}" data-id="${art.id}" title="Kaydet" aria-label="Kaydet">
              <svg viewBox="0 0 24 24" fill="${art.is_bookmarked ? "currentColor" : "none"}" stroke="currentColor" stroke-width="2">
                <path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/>
              </svg>
            </button>
          </div>
        </div>
      </article>
    `;
  }

  function bindArticleListEvents(container) {
    container.querySelectorAll(".article-card").forEach((card) => {
      card.addEventListener("click", (e) => {
        if (e.target.closest(".js-bookmark")) return;
        const id = Number(card.dataset.id);
        openArticleDetail(id);
      });
    });

    container.querySelectorAll(".js-bookmark").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const id = Number(btn.dataset.id);
        try {
          const updated = await api(`/api/articles/${id}/bookmark`, { method: "POST" });
          btn.classList.toggle("bookmarked", updated.is_bookmarked);
          btn.querySelector("svg").setAttribute("fill", updated.is_bookmarked ? "currentColor" : "none");
          showToast(updated.is_bookmarked ? "Haber kaydedildi" : "Kayıtlardan kaldırıldı");
          if (state.view === "bookmarks") loadBookmarks();
        } catch (err) {
          showToast("Kaydetme hatası: " + err.message);
        }
      });
    });
  }

  async function loadArticles() {
    const container = $("#articlesList");
    const params = new URLSearchParams({
      category: state.category,
      verified_only: String(state.verifiedOnly),
      limit: "50",
    });
    if (state.search.trim()) params.set("search", state.search.trim());

    try {
      const data = await api(`/api/articles?${params.toString()}`);
      state.articles = data.items || [];
      if (state.articles.length === 0) {
        container.innerHTML = `
          <div class="empty-state">
            <p>Bu filtreye uygun haber henüz yok.</p>
            <button class="btn btn-primary" id="emptyScanBtn">Şimdi Haberleri Tara</button>
          </div>
        `;
        $("#emptyScanBtn").addEventListener("click", triggerScan);
        return;
      }
      container.innerHTML = state.articles.map(renderArticleCard).join("");
      bindArticleListEvents(container);
    } catch (err) {
      container.innerHTML = `<div class="empty-state"><p>Haberler yüklenemedi: ${escapeHtml(err.message)}</p></div>`;
    }
  }

  async function loadBookmarks() {
    const container = $("#bookmarksList");
    try {
      const data = await api("/api/articles?bookmarked_only=true&limit=50");
      const items = data.items || [];
      if (!items.length) {
        container.innerHTML = `<div class="empty-state"><p>Henüz kaydettiğin bir haber yok.</p></div>`;
        return;
      }
      container.innerHTML = items.map(renderArticleCard).join("");
      bindArticleListEvents(container);
    } catch (err) {
      container.innerHTML = `<div class="empty-state"><p>Hata: ${escapeHtml(err.message)}</p></div>`;
    }
  }

  // Detail Bottom Sheet
  async function openArticleDetail(articleId) {
    try {
      const art = await api(`/api/articles/${articleId}`);
      const statusText =
        art.verification_status === "verified"
          ? "Doğrulanmış Haber"
          : art.verification_status === "developing"
          ? "Gelişmekte Olan Haber"
          : "Teyit Bekliyor";

      const sourcesHtml = (art.sources || [])
        .map(
          (s) => `
          <a class="source-link-row" href="${escapeHtml(s.url)}" target="_blank" rel="noopener">
            <div>
              <strong>${escapeHtml(s.name)}</strong>
              <div style="font-size:11.5px;color:var(--text-dim)">${escapeHtml(TIER_LABELS[s.tier] || s.tier)}</div>
            </div>
            <span style="color:var(--accent);font-weight:600">Aç ↗</span>
          </a>
        `
        )
        .join("");

      const tagsHtml = (art.tags || []).map((t) => `<span class="tag-chip">#${escapeHtml(t)}</span>`).join("");

      $("#sheetContent").innerHTML = `
        <div class="card-meta-top">
          <div class="meta-left">
            <span class="verif-badge ${escapeHtml(art.verification_status)}">${statusText} · %${art.verification_score}</span>
            <span class="cat-badge">${escapeHtml(CAT_LABELS[art.category] || art.category)}</span>
          </div>
          <span class="time-label">${timeAgo(art.published_at)}</span>
        </div>

        <h2 id="sheetTitle" style="margin:6px 0 8px;font-size:19px;line-height:1.35;">${escapeHtml(art.title_tr)}</h2>
        ${
          art.title_orig && art.title_orig !== art.title_tr
            ? `<p style="margin:0 0 10px;font-size:12.5px;color:var(--text-dim);">Orijinal: ${escapeHtml(art.title_orig)}</p>`
            : ""
        }
        <p style="margin:0;font-size:14.5px;color:#dce4f2;line-height:1.6;">${escapeHtml(art.summary_tr)}</p>

        <div class="verif-box ${art.verification_status !== "verified" ? "developing" : ""}">
          <div class="verif-box-head">
            <span>Doğrulama Raporu</span>
            <span>Güven: %${art.verification_score} · Önem: %${art.importance_score}</span>
          </div>
          <div class="meter-bar"><div class="meter-fill" style="width:${art.verification_score}%"></div></div>
          <p style="margin:4px 0 0;font-size:13px;color:#d7e5f5;">${escapeHtml(art.verification_note_tr)}</p>
        </div>

        ${tagsHtml ? `<div class="tags-row">${tagsHtml}</div>` : ""}

        <h4 style="margin:16px 0 8px;font-size:13px;color:var(--text-muted);text-transform:uppercase;letter-spacing:0.04em;">
          Doğrulayan Kaynaklar (${art.source_count})
        </h4>
        <div>${sourcesHtml}</div>

        <div class="sheet-actions">
          <a class="btn btn-primary" href="${escapeHtml(art.primary_url)}" target="_blank" rel="noopener">Kaynağa Git ↗</a>
          <button class="btn btn-secondary" id="sheetNotifyBtn">Cihaza Bildirim At</button>
        </div>
        <div class="sheet-actions" style="margin-top:8px;">
          <button class="btn btn-secondary" id="sheetBookmarkBtn">${art.is_bookmarked ? "★ Kayıtlı" : "☆ Kaydet"}</button>
          <button class="btn btn-secondary" id="sheetShareBtn">Paylaş</button>
        </div>
      `;

      $("#articleSheetBackdrop").classList.remove("hidden");

      $("#sheetNotifyBtn").addEventListener("click", async () => {
        try {
          const r = await api(`/api/articles/${art.id}/notify`, { method: "POST" });
          if (r.sent > 0) showToast(`Bildirim ${r.sent} cihaza gönderildi!`);
          else showToast(r.reason || "Bildirim gönderilemedi — önce Bildirimler sekmesinden izin ver.");
        } catch (err) {
          showToast("Bildirim hatası: " + err.message);
        }
      });

      $("#sheetBookmarkBtn").addEventListener("click", async () => {
        const updated = await api(`/api/articles/${art.id}/bookmark`, { method: "POST" });
        $("#sheetBookmarkBtn").textContent = updated.is_bookmarked ? "★ Kayıtlı" : "☆ Kaydet";
        loadArticles();
        showToast(updated.is_bookmarked ? "Kaydedildi" : "Kaldırıldı");
      });

      $("#sheetShareBtn").addEventListener("click", async () => {
        if (navigator.share) {
          try {
            await navigator.share({ title: art.title_tr, text: art.summary_tr, url: art.primary_url });
          } catch {}
        } else {
          await navigator.clipboard.writeText(`${art.title_tr}\n${art.primary_url}`).catch(() => {});
          showToast("Haber bağlantısı kopyalandı!");
        }
      });
    } catch (err) {
      showToast("Haber detayı açılamadı: " + err.message);
    }
  }

  function closeSheet() {
    $("#articleSheetBackdrop").classList.add("hidden");
  }

  // Push Notifications (iOS 16.4+ PWA Web Push)
  async function initServiceWorker() {
    if (!("serviceWorker" in navigator)) return;
    try {
      state.swRegistration = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
      if ("pushManager" in state.swRegistration) {
        state.pushSubscription = await state.swRegistration.pushManager.getSubscription();
        // Sunucu yeniden başlarsa cihaz aboneliğini sessizce yeniden senkronize et
        if (state.pushSubscription) {
          const subJson = state.pushSubscription.toJSON();
          if (subJson && subJson.endpoint && subJson.keys) {
            await api("/api/push/subscribe", {
              method: "POST",
              body: JSON.stringify({
                endpoint: subJson.endpoint,
                keys: { p256dh: subJson.keys.p256dh, auth: subJson.keys.auth },
                device_name: detectDeviceName(),
              }),
            }).catch(() => {});
          }
        }
      }
    } catch (err) {
      console.warn("Service Worker kaydı başarısız:", err);
    }
    refreshPushUI();
  }

  async function refreshPushUI() {
    const statusText = $("#pushStatusText");
    const toggleBtn = $("#togglePushBtn");
    const icon = $("#pushStatusIcon");
    const meta = $("#pushMetaInfo");

    let subCount = 0;
    try {
      const subs = await api("/api/push/subscriptions");
      subCount = subs.count || 0;
    } catch {}

    const pushSupported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

    if (!pushSupported) {
      icon.textContent = "📱";
      if (isIos() && !isStandalone()) {
        statusText.textContent = "iPhone'da bildirim için uygulamayı Safari'den 'Ana Ekrana Ekle' ile kurmalısın.";
      } else {
        statusText.textContent = "Bu tarayıcı/bağlam Web Push desteklemiyor (HTTPS + iOS Ana Ekran gerekir).";
      }
      toggleBtn.disabled = true;
      toggleBtn.textContent = "Ana Ekrana Ekle Gerekli";
      meta.textContent = `Sunucuda kayıtlı toplam cihaz: ${subCount}`;
      return;
    }

    toggleBtn.disabled = false;
    if (state.swRegistration && state.swRegistration.pushManager) {
      state.pushSubscription = await state.swRegistration.pushManager.getSubscription();
    }

    if (state.pushSubscription) {
      icon.textContent = "✅";
      statusText.textContent = "Bu cihaz bildirim almaya hazır! Doğrulanmış haberler anında düşecek.";
      toggleBtn.textContent = "Bildirimleri Kapat";
      toggleBtn.className = "btn btn-danger";
    } else if (Notification.permission === "denied") {
      icon.textContent = "🔕";
      statusText.textContent = "Bildirim izni engellenmiş. iOS Ayarlar > Bildirimler > DevPulse AI kısmından açabilirsin.";
      toggleBtn.textContent = "İzin Engellendi";
      toggleBtn.className = "btn btn-secondary";
    } else {
      icon.textContent = "🔔";
      statusText.textContent = "Henüz bu cihazda bildirim aktif değil. Tek dokunuşla açabilirsin.";
      toggleBtn.textContent = "Bildirimleri Aktifleştir";
      toggleBtn.className = "btn btn-primary";
    }

    meta.textContent = `Cihaz: ${detectDeviceName()} · Sunucuda kayıtlı aktif cihaz: ${subCount}`;
  }

  async function togglePushSubscription() {
    if (!state.swRegistration) {
      await initServiceWorker();
    }
    if (!state.swRegistration || !state.swRegistration.pushManager) {
      showToast("Push servisi hazır değil. HTTPS üzerinden Ana Ekrana ekleyip aç.");
      return;
    }

    if (state.pushSubscription) {
      try {
        const endpoint = state.pushSubscription.endpoint;
        await state.pushSubscription.unsubscribe();
        await api("/api/push/unsubscribe", {
          method: "POST",
          body: JSON.stringify({ endpoint }),
        });
        state.pushSubscription = null;
        showToast("Bu cihazda bildirimler kapatıldı.");
        refreshPushUI();
      } catch (err) {
        showToast("Kapatma hatası: " + err.message);
      }
      return;
    }

    try {
      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        showToast("Bildirim izni verilmedi.");
        refreshPushUI();
        return;
      }

      const { publicKey } = await api("/api/push/vapid-public-key");
      const subscription = await state.swRegistration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(publicKey),
      });

      const subJson = subscription.toJSON();
      await api("/api/push/subscribe", {
        method: "POST",
        body: JSON.stringify({
          endpoint: subJson.endpoint,
          keys: {
            p256dh: subJson.keys.p256dh,
            auth: subJson.keys.auth,
          },
          device_name: detectDeviceName(),
        }),
      });

      state.pushSubscription = subscription;
      showToast("Harika! iOS bildirimleri başarıyla aktifleştirildi.");
      refreshPushUI();
    } catch (err) {
      showToast("Bildirim aboneliği kurulamadı: " + err.message, 4500);
    }
  }

  async function sendTestNotification() {
    try {
      const res = await api("/api/push/test", { method: "POST" });
      if (res.sent > 0) {
        showToast(`Test bildirimi ${res.sent} cihaza gönderildi!`);
      } else {
        showToast(res.reason || "Kayıtlı cihaz bulunamadı. Önce 'Bildirimleri Aktifleştir'e bas.");
      }
      loadNotificationLogs();
    } catch (err) {
      showToast("Test bildirimi hatası: " + err.message);
    }
  }

  async function loadNotificationLogs() {
    const container = $("#notifLogsList");
    try {
      const data = await api("/api/notifications");
      const items = data.items || [];
      if (!items.length) {
        container.innerHTML = `<div class="empty-state"><p>Henüz gönderilmiş bir bildirim yok.</p></div>`;
        return;
      }
      container.innerHTML = items
        .map(
          (n) => `
          <div class="notif-item" ${n.article_id ? `style="cursor:pointer" data-article-id="${n.article_id}"` : ""}>
            <div class="notif-item-top">
              <span class="notif-item-title">${escapeHtml(n.title)}</span>
              <span class="time-label">${timeAgo(n.sent_at)}</span>
            </div>
            <p class="notif-item-body">${escapeHtml(n.body)}</p>
            <div style="margin-top:6px;font-size:11.5px;color:${n.status === "sent" ? "var(--verified-text)" : "var(--developing-text)"}">
              ${n.status === "sent" ? `✓ ${n.delivered_count} cihaza iletildi` : `Durum: ${escapeHtml(n.status)} ${escapeHtml(n.error || "")}`}
            </div>
          </div>
        `
        )
        .join("");

      container.querySelectorAll("[data-article-id]").forEach((el) => {
        el.addEventListener("click", () => openArticleDetail(Number(el.dataset.articleId)));
      });
    } catch (err) {
      container.innerHTML = `<div class="empty-state"><p>Geçmiş yüklenemedi.</p></div>`;
    }
  }

  // Settings
  async function loadSettings() {
    try {
      const s = await api("/api/settings");
      const badge = $("#geminiStatusBadge");
      badge.textContent = s.has_gemini_api_key ? `Aktif (${s.gemini_api_key_masked})` : "Anahtar Yok";
      badge.classList.toggle("active", !!s.has_gemini_api_key);

      $("#geminiKeyInput").value = "";
      $("#geminiModelInput").value = s.gemini_model || "gemini-2.5-flash";
      $("#minVerifInput").value = s.min_verification_score ?? 72;
      $("#minVerifVal").textContent = `%${s.min_verification_score ?? 72}`;
      $("#minImpInput").value = s.min_importance_score ?? 65;
      $("#minImpVal").textContent = `%${s.min_importance_score ?? 65}`;
      $("#scanIntervalInput").value = String(s.scan_interval_minutes ?? 30);
      $("#dailyLimitInput").value = s.daily_notification_limit ?? 8;
      $("#quietEnabledInput").checked = !!s.quiet_hours_enabled;
      $("#quietStartInput").value = s.quiet_hours_start || "23:30";
      $("#quietEndInput").value = s.quiet_hours_end || "08:00";

      const cats = new Set(s.categories || []);
      $$("#settingsCategories input[type=checkbox]").forEach((cb) => {
        cb.checked = cats.has(cb.value);
      });
    } catch (err) {
      showToast("Ayarlar yüklenemedi: " + err.message);
    }
  }

  async function saveSettings(e) {
    e.preventDefault();
    const cats = $$("#settingsCategories input[type=checkbox]:checked").map((cb) => cb.value);
    const keyVal = $("#geminiKeyInput").value.trim();

    const payload = {
      gemini_api_key: keyVal ? keyVal : "__UNCHANGED__",
      gemini_model: $("#geminiModelInput").value,
      scan_interval_minutes: Number($("#scanIntervalInput").value),
      min_verification_score: Number($("#minVerifInput").value),
      min_importance_score: Number($("#minImpInput").value),
      daily_notification_limit: Number($("#dailyLimitInput").value),
      quiet_hours_enabled: $("#quietEnabledInput").checked,
      quiet_hours_start: $("#quietStartInput").value,
      quiet_hours_end: $("#quietEndInput").value,
      categories: cats,
    };

    try {
      await api("/api/settings", { method: "PUT", body: JSON.stringify(payload) });
      showToast("Ayarlar kaydedildi!");
      await loadSettings();
      await loadStats();
    } catch (err) {
      showToast("Kaydetme hatası: " + err.message);
    }
  }

  async function loadSources() {
    try {
      const data = await api("/api/sources");
      $("#sourcesGrid").innerHTML = (data.sources || [])
        .map(
          (s) => `
          <div class="source-item">
            <strong>${escapeHtml(s.name)}</strong>
            <span class="source-item-tier">${escapeHtml(TIER_LABELS[s.tier] || s.tier)}</span>
          </div>
        `
        )
        .join("");
    } catch {}
  }

  // Init & Event Bindings
  function bindEvents() {
    $$(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });

    $("#scanBtn").addEventListener("click", triggerScan);

    $$(".cat-pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        $$(".cat-pill").forEach((p) => p.classList.remove("active"));
        pill.classList.add("active");
        state.category = pill.dataset.cat;
        loadArticles();
      });
    });

    $("#verifiedOnlyToggle").addEventListener("change", (e) => {
      state.verifiedOnly = e.target.checked;
      loadArticles();
    });

    let searchTimer;
    $("#searchInput").addEventListener("input", (e) => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        state.search = e.target.value;
        loadArticles();
      }, 280);
    });

    $("#articleSheetBackdrop").addEventListener("click", (e) => {
      if (e.target.id === "articleSheetBackdrop") closeSheet();
    });

    $("#togglePushBtn").addEventListener("click", togglePushSubscription);
    $("#testPushBtn").addEventListener("click", sendTestNotification);
    $("#refreshNotifBtn").addEventListener("click", loadNotificationLogs);

    $("#minVerifInput").addEventListener("input", (e) => {
      $("#minVerifVal").textContent = `%${e.target.value}`;
    });
    $("#minImpInput").addEventListener("input", (e) => {
      $("#minImpVal").textContent = `%${e.target.value}`;
    });
    $("#settingsForm").addEventListener("submit", saveSettings);
  }

  async function bootstrap() {
    setupIosInstallBanner();
    bindEvents();
    await initServiceWorker();
    await Promise.all([loadStats(), loadArticles()]);

    // Bildirimden tıklanıp açıldıysa ilgili haberi doğrudan aç
    const urlParams = new URLSearchParams(window.location.search);
    const artId = urlParams.get("article");
    if (artId && /^\d+$/.test(artId)) {
      openArticleDetail(Number(artId));
    }
  }

  bootstrap();
})();
