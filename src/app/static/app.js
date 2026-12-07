/**
 * FundFacts chat UI — wired to /api/ask, styled from Stitch FundFacts designs.
 * Set window.FUNDFACHS_API_BASE (via config.js) for Vercel → Railway; leave empty for same-origin.
 */
(function () {
  "use strict";

  const API_BASE = String(
    (typeof window !== "undefined" && window.FUNDFACHS_API_BASE) || ""
  ).replace(/\/$/, "");

  function apiUrl(path) {
    const p = path.startsWith("/") ? path : "/" + path;
    return API_BASE ? API_BASE + p : p;
  }

  const FOOTER_RE = /Last updated from sources:\s*.+$/im;

  /** @type {Record<string, {scheme_id:string,name:string,amc:string,category:string,url:string}>} */
  let schemesById = {};
  /** @type {Array<{id:string,title:string,messages:Array}>} */
  let threads = [];
  let activeThreadId = null;
  let busy = false;

  const els = {
    welcome: document.getElementById("welcome-state"),
    thread: document.getElementById("thread-messages"),
    chatContainer: document.getElementById("chat-container"),
    form: document.getElementById("composer-form"),
    input: document.getElementById("query-input"),
    sendBtn: document.getElementById("send-btn"),
    newChatBtn: document.getElementById("new-chat-btn"),
    newChatBtnMobile: document.getElementById("new-chat-btn-mobile"),
    threadList: document.getElementById("thread-list"),
    threadListMobile: document.getElementById("thread-list-mobile"),
    covered: document.getElementById("covered-schemes"),
    aboutModal: document.getElementById("about-modal"),
    openAbout: document.getElementById("open-about-btn"),
    closeAboutX: document.getElementById("close-about-x"),
    closeAboutBtn: document.getElementById("close-about-btn"),
    mobileThreads: document.getElementById("mobile-threads"),
    mobileSidebarBtn: document.getElementById("mobile-sidebar-btn"),
    closeMobileThreads: document.getElementById("close-mobile-threads"),
  };

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function displayUrl(url) {
    return String(url || "")
      .replace(/^https?:\/\//i, "")
      .replace(/\/$/, "");
  }

  function formatSourceDate(iso) {
    if (!iso) return "";
    const raw = String(iso).slice(0, 10);
    const m = raw.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (!m) return raw;
    const months = [
      "Jan", "Feb", "Mar", "Apr", "May", "Jun",
      "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
    ];
    const day = Number(m[3]);
    const month = months[Number(m[2]) - 1] || m[2];
    return day + " " + month + " " + m[1];
  }

  function schemeTag(schemeId) {
    const s = schemesById[schemeId];
    if (!s) return schemeId || "";
    return s.name
      .replace(/\s+Direct(?:\s+Plan)?\s+Growth$/i, "")
      .replace(/\s+Fund$/i, "")
      .trim() || s.name;
  }

  function stripFooter(text) {
    return String(text || "").replace(FOOTER_RE, "").trim();
  }

  function inferKind(resp) {
    if (resp.kind) return resp.kind;
    if (resp.type === "answer") return "factual";
    const url = (resp.citation_url || "").toLowerCase();
    const text = (resp.text || "").toLowerCase();
    if (text.includes("pan") || text.includes("aadhaar") || text.includes("personal")) {
      return "pii_or_account";
    }
    if (text.includes("do not calculate") || text.includes("performance")) {
      return "performance";
    }
    if (text.includes("advice") || text.includes("recommend")) {
      return "advisory";
    }
    if (url.includes("groww.in")) return "performance";
    return "out_of_scope";
  }

  function showConversation() {
    els.welcome.classList.add("hidden");
    els.thread.classList.remove("hidden");
    els.thread.classList.add("flex");
    els.chatContainer.classList.remove("justify-center");
  }

  function showWelcome() {
    els.thread.innerHTML = "";
    els.thread.classList.add("hidden");
    els.thread.classList.remove("flex");
    els.welcome.classList.remove("hidden");
    els.chatContainer.classList.add("justify-center");
  }

  function appendNode(node) {
    node.classList.add("animate-msg-in");
    els.thread.appendChild(node);
    node.scrollIntoView({ behavior: "smooth", block: "end" });
  }

  function renderUserBubble(question, redacted) {
    const div = document.createElement("div");
    div.className =
      "self-end max-w-lg rounded-md bg-light-primary text-light-on-primary px-4 py-3 font-body text-body-md";
    div.textContent = redacted
      ? "[Personal identifier redacted — message blocked]"
      : question;
    appendNode(div);
  }

  function renderLoading() {
    const div = document.createElement("div");
    div.id = "loading-indicator";
    div.setAttribute("aria-live", "polite");
    div.className =
      "rounded-md border border-light-outline-variant bg-light-surface-container-lowest p-5 flex flex-col gap-3";
    div.innerHTML =
      '<div class="flex items-center gap-2.5">' +
      '<span class="material-symbols-outlined text-[18px] text-light-primary animate-spin" aria-hidden="true">progress_activity</span>' +
      '<span class="font-label text-label-md text-light-on-surface-variant">Looking up…</span>' +
      "</div>" +
      '<div class="flex flex-col gap-2 animate-pulse" aria-hidden="true">' +
      '<div class="h-3.5 w-11/12 rounded-sm bg-light-surface-container"></div>' +
      '<div class="h-3.5 w-8/12 rounded-sm bg-light-surface-container"></div>' +
      "</div>";
    appendNode(div);
  }

  function removeLoading() {
    const el = document.getElementById("loading-indicator");
    if (el) el.remove();
  }

  function renderFactual(resp) {
    const body = stripFooter(resp.text);
    const tag = schemeTag(resp.scheme_id);
    const url = resp.citation_url || "";
    const date = formatSourceDate(resp.last_updated_from_sources);
    const article = document.createElement("article");
    article.className =
      "rounded-md border border-light-outline-variant bg-light-surface-container-lowest p-5 flex flex-col gap-3.5";
    article.innerHTML =
      (tag
        ? '<header class="flex items-center justify-between gap-3">' +
          '<span class="inline-flex items-center px-2.5 py-0.5 rounded-full bg-light-surface-container-low border border-light-outline-variant text-light-on-surface-variant font-label text-label-sm">' +
          escapeHtml(tag) +
          "</span></header>"
        : "") +
      '<p class="font-body text-body-md text-light-on-surface text-pretty">' +
      escapeHtml(body) +
      "</p>" +
      '<footer class="pt-3 border-t border-light-outline-variant flex flex-col gap-2">' +
      '<div class="flex items-center justify-between gap-2 flex-wrap">' +
      '<span class="font-label text-label-sm text-light-on-surface-variant uppercase tracking-wider">Source</span>' +
      (url
        ? '<a href="' +
          escapeHtml(url) +
          '" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 font-label text-label-md text-light-primary hover:underline">' +
          "<span>" +
          escapeHtml(displayUrl(url)) +
          "</span>" +
          '<span class="material-symbols-outlined text-[15px]" aria-hidden="true">open_in_new</span></a>'
        : "") +
      "</div>" +
      (date
        ? '<p class="font-mono text-mono-sm text-light-on-surface-variant tabular-nums">Last updated from sources: ' +
          escapeHtml(date) +
          "</p>"
        : "") +
      "</footer>";
    appendNode(article);
  }

  function renderAdvisory(resp) {
    const article = document.createElement("article");
    article.className =
      "rounded-md border border-light-outline-variant bg-warning-container p-5 flex flex-col gap-3";
    const url = resp.citation_url || "https://www.amfiindia.com/investor-corner";
    article.innerHTML =
      '<header class="flex items-center gap-2">' +
      '<span class="material-symbols-outlined text-[18px] text-warning" aria-hidden="true">info</span>' +
      '<h2 class="font-title text-title-md text-on-warning-container">Outside facts-only scope</h2>' +
      "</header>" +
      '<p class="font-body text-body-md text-on-warning-container text-pretty">' +
      escapeHtml(resp.text) +
      "</p>" +
      '<footer class="pt-2.5 border-t border-light-outline-variant flex items-center justify-between gap-2 flex-wrap">' +
      '<span class="font-label text-label-sm text-on-warning-container">Learn more</span>' +
      '<a href="' +
      escapeHtml(url) +
      '" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 font-label text-label-md text-warning hover:underline">' +
      "<span>" +
      escapeHtml(displayUrl(url)) +
      '</span><span class="material-symbols-outlined text-[15px]" aria-hidden="true">open_in_new</span></a>' +
      "</footer>";
    appendNode(article);
  }

  function renderPerformance(resp) {
    const article = document.createElement("article");
    article.className =
      "rounded-md border border-light-outline-variant bg-info-container p-5 flex flex-col gap-3";
    const url = resp.citation_url || "";
    article.innerHTML =
      '<header class="flex items-center gap-2">' +
      '<span class="material-symbols-outlined text-[18px] text-info" aria-hidden="true">open_in_new</span>' +
      '<h2 class="font-title text-title-md text-on-info-container">Performance not available here</h2>' +
      "</header>" +
      '<p class="font-body text-body-md text-on-info-container text-pretty">' +
      escapeHtml(resp.text) +
      "</p>" +
      (url
        ? '<footer class="pt-2.5 border-t border-light-outline-variant flex items-center justify-between gap-2 flex-wrap">' +
          '<span class="font-label text-label-sm text-on-info-container uppercase tracking-wider">Official source</span>' +
          '<a href="' +
          escapeHtml(url) +
          '" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 font-label text-label-md text-info hover:underline">' +
          "<span>" +
          escapeHtml(displayUrl(url)) +
          '</span><span class="material-symbols-outlined text-[15px]" aria-hidden="true">open_in_new</span></a></footer>'
        : "");
    appendNode(article);
  }

  function renderPii(resp) {
    const article = document.createElement("article");
    article.className =
      "rounded-md border border-light-error bg-light-error-container p-5 flex flex-col gap-2.5";
    article.innerHTML =
      '<header class="flex items-center gap-2">' +
      '<span class="material-symbols-outlined text-[18px] text-light-error" aria-hidden="true">shield</span>' +
      '<h2 class="font-title text-title-md text-light-on-error-container">Personal details blocked</h2>' +
      "</header>" +
      '<p class="font-body text-body-md text-light-on-error-container text-pretty">' +
      escapeHtml(resp.text) +
      "</p>";
    appendNode(article);
  }

  function renderOutOfScope(resp) {
    const article = document.createElement("article");
    article.className =
      "rounded-md border border-light-outline-variant bg-light-surface-container-lowest p-5 flex flex-col gap-3";
    const chips = Object.values(schemesById)
      .slice(0, 5)
      .map(function (s) {
        return (
          '<span class="px-2.5 py-0.5 rounded-full bg-light-surface-container-low border border-light-outline-variant font-label text-label-sm text-light-on-surface">' +
          escapeHtml(schemeTag(s.scheme_id)) +
          "</span>"
        );
      })
      .join("");
    const url = resp.citation_url || "";
    article.innerHTML =
      '<header class="flex items-center gap-2">' +
      '<span class="material-symbols-outlined text-[18px] text-light-on-surface-variant" aria-hidden="true">folder_off</span>' +
      '<h2 class="font-title text-title-md text-light-on-surface">Not in coverage</h2>' +
      "</header>" +
      '<p class="font-body text-body-md text-light-on-surface-variant text-pretty">' +
      escapeHtml(resp.text) +
      "</p>" +
      (chips ? '<div class="flex flex-wrap gap-1.5 pt-1">' + chips + "</div>" : "") +
      (url
        ? '<footer class="pt-2.5 border-t border-light-outline-variant">' +
          '<a href="' +
          escapeHtml(url) +
          '" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 font-label text-label-md text-light-primary hover:underline">' +
          "<span>" +
          escapeHtml(displayUrl(url)) +
          '</span><span class="material-symbols-outlined text-[15px]" aria-hidden="true">open_in_new</span></a></footer>'
        : "");
    appendNode(article);
  }

  function renderError(message) {
    const article = document.createElement("article");
    article.className =
      "rounded-md border border-light-outline-variant bg-light-surface-container-low p-5";
    article.innerHTML =
      '<p class="font-body text-body-md text-light-on-surface-variant">' +
      escapeHtml(message) +
      "</p>";
    appendNode(article);
  }

  function renderResponse(resp) {
    const kind = inferKind(resp);
    if (resp.type === "answer" || kind === "factual") {
      renderFactual(resp);
      return;
    }
    if (kind === "advisory") return renderAdvisory(resp);
    if (kind === "performance") return renderPerformance(resp);
    if (kind === "pii_or_account") return renderPii(resp);
    return renderOutOfScope(resp);
  }

  function truncateTitle(q) {
    const t = String(q || "").trim();
    return t.length > 36 ? t.slice(0, 33) + "…" : t;
  }

  function ensureActiveThread(question) {
    if (!activeThreadId) {
      activeThreadId = "t-" + Date.now();
      threads.unshift({
        id: activeThreadId,
        title: truncateTitle(question),
        messages: [],
      });
      renderThreadList();
    }
  }

  function renderThreadList() {
    function fill(container) {
      if (!container) return;
      if (!threads.length) {
        container.innerHTML = "";
        return;
      }
      container.innerHTML = threads
        .map(function (t) {
          const active = t.id === activeThreadId;
          return (
            '<button type="button" data-thread-id="' +
            escapeHtml(t.id) +
            '" class="thread-item w-full text-left px-2.5 py-2 rounded font-body text-body-sm flex items-center gap-2 transition-colors duration-state-change ' +
            (active
              ? "bg-light-surface-container text-light-on-surface"
              : "text-light-on-surface-variant hover:bg-light-surface-container") +
            '">' +
            '<span class="material-symbols-outlined text-[16px] shrink-0 ' +
            (active ? "text-light-primary" : "") +
            '" aria-hidden="true">chat_bubble_outline</span>' +
            '<span class="truncate">' +
            escapeHtml(t.title) +
            "</span></button>"
          );
        })
        .join("");
    }
    fill(els.threadList);
    fill(els.threadListMobile);

    document.querySelectorAll(".thread-item").forEach(function (btn) {
      btn.addEventListener("click", function () {
        switchThread(btn.getAttribute("data-thread-id"));
        if (els.mobileThreads && els.mobileThreads.open) els.mobileThreads.close();
      });
    });
  }

  function switchThread(id) {
    const t = threads.find(function (x) {
      return x.id === id;
    });
    if (!t) return;
    activeThreadId = id;
    showConversation();
    els.thread.innerHTML = "";
    t.messages.forEach(function (m) {
      if (m.role === "user") renderUserBubble(m.text, m.redacted);
      else renderResponse(m.resp);
    });
    renderThreadList();
  }

  function startNewChat() {
    activeThreadId = null;
    showWelcome();
    renderThreadList();
    els.input.focus();
  }

  async function submitQuestion(question) {
    const q = String(question || "").trim();
    if (!q || busy) return;

    busy = true;
    els.sendBtn.disabled = true;
    showConversation();
    ensureActiveThread(q);

    // Optimistic user bubble; may redact after PII response.
    renderUserBubble(q, false);
    renderLoading();

    let resp;
    try {
      const res = await fetch(apiUrl("/api/ask"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q }),
      });
      if (!res.ok) {
        const err = await res.json().catch(function () {
          return {};
        });
        throw new Error(err.detail || "Request failed (" + res.status + ")");
      }
      resp = await res.json();
    } catch (err) {
      removeLoading();
      renderError(
        err && err.message
          ? err.message
          : "Unable to reach FundFacts right now. Please try again."
      );
      busy = false;
      els.sendBtn.disabled = false;
      return;
    }

    removeLoading();

    const kind = inferKind(resp);
    const isPii = kind === "pii_or_account";

    // Replace last user bubble with redacted copy for PII.
    if (isPii) {
      const bubbles = els.thread.querySelectorAll(".self-end");
      const last = bubbles[bubbles.length - 1];
      if (last) {
        last.textContent = "[Personal identifier redacted — message blocked]";
      }
    }

    renderResponse(resp);

    const thread = threads.find(function (t) {
      return t.id === activeThreadId;
    });
    if (thread) {
      thread.messages.push({
        role: "user",
        text: q,
        redacted: isPii,
      });
      thread.messages.push({ role: "assistant", resp: resp });
    }

    busy = false;
    els.sendBtn.disabled = false;
    els.input.focus();
  }

  function renderCoveredSchemes(schemes) {
    if (!els.covered) return;
    const byAmc = { hdfc: [], icici: [] };
    schemes.forEach(function (s) {
      const key = (s.amc || "").toLowerCase();
      if (key === "hdfc") byAmc.hdfc.push(s);
      else if (key === "icici") byAmc.icici.push(s);
    });

    function block(title, list) {
      return (
        '<div class="flex flex-col gap-1.5">' +
        '<span class="font-label text-label-sm text-light-on-surface-variant">' +
        escapeHtml(title) +
        "</span>" +
        '<div class="flex flex-wrap gap-1.5">' +
        list
          .map(function (s) {
            return (
              '<span class="px-2.5 py-0.5 rounded-full bg-light-surface-container-low border border-light-outline-variant font-body text-body-sm text-light-on-surface">' +
              escapeHtml(s.category || schemeTag(s.scheme_id)) +
              "</span>"
            );
          })
          .join("") +
        "</div></div>"
      );
    }

    els.covered.innerHTML =
      block("HDFC", byAmc.hdfc) + block("ICICI Prudential", byAmc.icici);
  }

  async function loadMeta() {
    try {
      const res = await fetch(apiUrl("/api/meta"));
      if (!res.ok) return;
      const data = await res.json();
      (data.schemes || []).forEach(function (s) {
        schemesById[s.scheme_id] = s;
      });
      renderCoveredSchemes(data.schemes || []);
    } catch (_) {
      /* offline / first paint still works with static chips empty */
    }
  }

  // Events
  if (els.openAbout && els.aboutModal) {
    els.openAbout.addEventListener("click", function () {
      els.aboutModal.showModal();
    });
  }
  [els.closeAboutX, els.closeAboutBtn].forEach(function (btn) {
    if (btn && els.aboutModal) {
      btn.addEventListener("click", function () {
        els.aboutModal.close();
      });
    }
  });

  if (els.mobileSidebarBtn && els.mobileThreads) {
    els.mobileSidebarBtn.addEventListener("click", function () {
      els.mobileThreads.showModal();
    });
  }
  if (els.closeMobileThreads && els.mobileThreads) {
    els.closeMobileThreads.addEventListener("click", function () {
      els.mobileThreads.close();
    });
  }

  document.querySelectorAll(".example-chip").forEach(function (chip) {
    chip.addEventListener("click", function () {
      const q = chip.getAttribute("data-example-query");
      if (q) submitQuestion(q);
    });
  });

  if (els.form) {
    els.form.addEventListener("submit", function (e) {
      e.preventDefault();
      const val = els.input.value.trim();
      if (!val) return;
      els.input.value = "";
      submitQuestion(val);
    });
  }

  if (els.newChatBtn) els.newChatBtn.addEventListener("click", startNewChat);
  if (els.newChatBtnMobile) {
    els.newChatBtnMobile.addEventListener("click", function () {
      startNewChat();
      if (els.mobileThreads && els.mobileThreads.open) els.mobileThreads.close();
    });
  }

  renderThreadList();
  loadMeta();
})();
