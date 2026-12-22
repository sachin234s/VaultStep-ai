/* VaultStep Frontend Logic — CSP-safe, zero inline handlers, Indian INR formatting */
(function () {
  "use strict";

  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  let csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";
  const pagePath = document.body.getAttribute("data-page") || "/";

  function updateCsrfToken(nextToken) {
    if (!nextToken) return;
    csrfToken = nextToken;
    if (csrfMeta) csrfMeta.setAttribute("content", nextToken);
  }

  function isAdminRole(role) {
    return role === "ADMIN" || role === "SUPERADMIN";
  }

  function esc(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatINR(num) {
    const n = Math.round(Number(num) || 0);
    return (n < 0 ? "-₹" : "₹") + Math.abs(n).toLocaleString("en-IN");
  }

  function renderPager(el, pg, onPage) {
    if (!el) return;
    if (!pg || !pg.total) {
      el.classList.add("hidden");
      el.replaceChildren();
      return;
    }
    el.classList.remove("hidden");
    el.innerHTML = `
      <span class="muted">${esc(t("pager_page"))} ${pg.page} ${esc(t("pager_of"))} ${pg.total_pages} (${pg.total} ${esc(t("pager_total"))})</span>
      <div class="pager-controls">
        <button type="button" class="btn btn-secondary btn-sm pager-prev" ${pg.has_prev ? "" : "disabled"}>${esc(t("pager_prev"))}</button>
        <button type="button" class="btn btn-secondary btn-sm pager-next" ${pg.has_next ? "" : "disabled"}>${esc(t("pager_next"))}</button>
      </div>
    `;
    const prevBtn = el.querySelector(".pager-prev");
    const nextBtn = el.querySelector(".pager-next");
    if (prevBtn && pg.has_prev) prevBtn.addEventListener("click", () => onPage(pg.page - 1));
    if (nextBtn && pg.has_next) nextBtn.addEventListener("click", () => onPage(pg.page + 1));
  }

  const topLoadBar = document.getElementById("top-load-bar");
  let activeFetchCount = 0;
  let bootLoadActive = Boolean(topLoadBar && topLoadBar.classList.contains("is-active"));

  function syncTopLoadBar() {
    if (!topLoadBar) return;
    const busy = bootLoadActive || activeFetchCount > 0;
    topLoadBar.classList.toggle("is-active", busy);
    topLoadBar.setAttribute("aria-hidden", busy ? "false" : "true");
  }

  function beginTopLoad() {
    activeFetchCount += 1;
    syncTopLoadBar();
  }

  function endTopLoad() {
    activeFetchCount = Math.max(0, activeFetchCount - 1);
    syncTopLoadBar();
  }

  async function apiFetch(url, options = {}) {
    beginTopLoad();
    try {
      const headers = Object.assign(
        { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
        options.headers || {}
      );
      let resp = await fetch(url, Object.assign({}, options, { headers }));
      let data = await resp.json().catch(() => ({}));
      // A stale page token (session renewed in another tab, cookie rotated) is recoverable:
      // fetch the current token once and retry the same request.
      if (resp.status === 403 && /CSRF/i.test(String(data.error || "")) && !options._csrfRetried) {
        try {
          const fresh = await fetch("/api/session", { headers: { Accept: "application/json" } }).then((r) => r.json());
          if (fresh && fresh.csrf_token) {
            updateCsrfToken(fresh.csrf_token);
            headers["X-CSRF-Token"] = fresh.csrf_token;
            resp = await fetch(url, Object.assign({}, options, { headers, _csrfRetried: true }));
            data = await resp.json().catch(() => ({}));
          }
        } catch (e) { /* fall through to the original error */ }
      }
      if (!resp.ok) {
        const err = new Error(data.error || "Request failed");
        err.fieldErrors = data.field_errors || {};
        err.status = resp.status;
        err.code = data.code || "";
        throw err;
      }
      return data;
    } finally {
      endTopLoad();
    }
  }

  document.addEventListener("click", (e) => {
    const link = e.target && e.target.closest ? e.target.closest("a[href]") : null;
    if (!link) return;
    const href = link.getAttribute("href") || "";
    if (
      href.startsWith("/") &&
      !href.startsWith("/#") &&
      link.target !== "_blank" &&
      !link.hasAttribute("download") &&
      e.button === 0 &&
      !e.metaKey &&
      !e.ctrlKey &&
      !e.shiftKey &&
      !e.altKey
    ) {
      bootLoadActive = true;
      syncTopLoadBar();
    }
  });
  window.addEventListener("pageshow", () => {
    bootLoadActive = false;
    activeFetchCount = 0;
    syncTopLoadBar();
  });
  queueMicrotask(() => {
    bootLoadActive = false;
    syncTopLoadBar();
  });

  async function withButtonBusy(btn, busyLabel, fn) {
    if (!btn) return fn();
    if (btn.disabled) return;
    const orig = btn.textContent;
    btn.disabled = true;
    if (busyLabel) btn.textContent = busyLabel;
    try {
      return await fn();
    } finally {
      btn.disabled = false;
      btn.textContent = orig;
    }
  }

  function renderCopilotResult(containerEl, copilot) {
    if (!containerEl || !copilot) return;
    containerEl.classList.remove("hidden");
    const traceHtml = (copilot.agent_trace || [])
      .map((step) => `<span class="agent-step-pill">${esc(svText(step))}</span>`)
      .join("");
    const citesHtml = (copilot.citations || []).length
      ? `<div class="muted"><strong>${esc(t("sv_src"))}:</strong><ul class="citation-list">${copilot.citations
          .map((c) => `<li><a href="${esc(c.url)}" target="_blank" rel="noopener noreferrer">${esc(c.title || c.url)}</a></li>`)
          .join("")}</ul></div>`
      : "";
    containerEl.innerHTML = `
      <div class="agent-trace-row">${traceHtml}<span class="pill">${esc(copilot.model || "multi-agent")}</span></div>
      <div class="copilot-answer-box">${esc(String(copilot.answer || "").split("\n").map((ln) => (ln.startsWith("• ") ? "• " + svText(ln.slice(2)) : svText(ln))).join("\n"))}</div>
      ${citesHtml}
    `;
  }

  // Phase 1: Toast, Theme Toggle, SVG Donut & DICGC Meters, and Global Floating Copilot Drawer
  const toastEl = document.getElementById("toast-banner");
  let toastTimer = null;
  function showToast(msg) {
    if (!toastEl || !msg) return;
    toastEl.textContent = msg;
    toastEl.classList.remove("hidden");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.add("hidden"), 2600);
  }

  const btnSettingsMenu = document.getElementById("btn-settings-menu");
  const settingsDropdown = document.getElementById("settings-dropdown");
  if (btnSettingsMenu && settingsDropdown) {
    btnSettingsMenu.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = settingsDropdown.classList.toggle("hidden");
      btnSettingsMenu.setAttribute("aria-expanded", String(!open));
    });
    document.addEventListener("click", () => {
      if (!settingsDropdown.classList.contains("hidden")) {
        settingsDropdown.classList.add("hidden");
        btnSettingsMenu.setAttribute("aria-expanded", "false");
      }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !settingsDropdown.classList.contains("hidden")) {
        settingsDropdown.classList.add("hidden");
        btnSettingsMenu.setAttribute("aria-expanded", "false");
        btnSettingsMenu.focus();
      }
    });
    settingsDropdown.addEventListener("click", (e) => e.stopPropagation());
  }

  const themeBtn = document.getElementById("theme-toggle-btn");
  function applyTheme(theme) {
    const tMode = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", tMode);
    document.documentElement.style.colorScheme = tMode;
    const csMeta = document.querySelector('meta[name="color-scheme"]');
    if (csMeta) csMeta.setAttribute("content", tMode);
    localStorage.setItem("vs_theme", tMode);
    if (themeBtn) themeBtn.textContent = tMode === "dark" ? "☀️" : "🌙";
  }
  const savedTheme = localStorage.getItem("vs_theme") ||
    (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  applyTheme(savedTheme);
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      applyTheme(next);
      showToast(next === "dark" ? "Dark mode enabled" : "Light mode enabled");
    });
  }

  const VIZ_PALETTE = ["#0f766e", "#0ea5e9", "#f59e0b", "#8b5cf6", "#ec4899", "#14b8a6"];
  function buildDonutSvg(title, slices) {
    const valid = (slices || []).filter((s) => Number(s.value) > 0);
    const total = valid.reduce((acc, s) => acc + Number(s.value), 0);
    if (!total) return "";
    const r = 42;
    const circ = 2 * Math.PI * r;
    let offset = 0;
    const circles = valid
      .map((s, idx) => {
        const frac = Number(s.value) / total;
        const dash = frac * circ;
        const color = VIZ_PALETTE[idx % VIZ_PALETTE.length];
        const seg = `<circle cx="55" cy="55" r="${r}" fill="transparent" stroke="${color}" stroke-width="14" stroke-dasharray="${dash.toFixed(2)} ${(circ - dash).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 55 55)"></circle>`;
        offset += dash;
        return seg;
      })
      .join("");
    const legend = valid
      .map((s, idx) => {
        const pct = Math.round((Number(s.value) / total) * 100);
        const color = VIZ_PALETTE[idx % VIZ_PALETTE.length];
        return `<li><span class="legend-swatch" style="background:${color}"></span><span>${esc(s.label)}</span><strong class="muted">${pct}%</strong></li>`;
      })
      .join("");
    return `
      <div class="viz-card">
        <h4>${esc(title)}</h4>
        <div class="donut-wrap">
          <svg class="donut-svg" viewBox="0 0 110 110" role="img" aria-label="${esc(title)}">
            ${circles}
          </svg>
          <ul class="donut-legend">${legend}</ul>
        </div>
      </div>
    `;
  }

  function buildDicgcMetersHtml(items) {
    if (!items || !items.length) return "";
    const cap = 500000;
    const rows = items
      .slice(0, 5)
      .map((it) => {
        const amt = Number(it.value) || 0;
        const pct = Math.min(100, Math.round((amt / cap) * 100));
        const cls = amt > cap ? "is-danger" : pct >= 85 ? "is-warn" : "";
        return `
          <div>
            <div class="dicgc-meter-head">
              <span>${esc(it.label)}</span>
              <strong>${formatINR(amt)} / ₹5L</strong>
            </div>
            <div class="dicgc-meter-track">
              <div class="dicgc-meter-fill ${cls}" style="width:${pct}%"></div>
            </div>
          </div>
        `;
      })
      .join("");
    return `<div class="viz-card"><h4>DICGC ₹5L Insured Cap Meter</h4><div class="dicgc-meter-list">${rows}</div></div>`;
  }

  // Global Floating Copilot Drawer (works on every page)
  const copilotFab = document.getElementById("copilot-fab");
  const copilotDrawer = document.getElementById("copilot-drawer");
  const copilotBackdrop = document.getElementById("copilot-drawer-backdrop");
  const btnCloseCopilot = document.getElementById("btn-close-copilot");
  const copilotForm = document.getElementById("copilot-form");
  const copilotPrompt = document.getElementById("copilot-prompt");
  const copilotLiveSearch = document.getElementById("copilot-live-search");
  const copilotError = document.getElementById("copilot-error");
  const copilotOutput = document.getElementById("copilot-output");
  const btnCopilotAsk = document.getElementById("btn-copilot-ask");

  function toggleCopilotDrawer(open) {
    if (!copilotDrawer || !copilotBackdrop) return;
    copilotDrawer.classList.toggle("hidden", !open);
    copilotBackdrop.classList.toggle("hidden", !open);
    if (open && copilotPrompt) copilotPrompt.focus();
  }
  if (copilotFab) copilotFab.addEventListener("click", () => toggleCopilotDrawer(true));
  if (btnCloseCopilot) btnCloseCopilot.addEventListener("click", () => toggleCopilotDrawer(false));
  if (copilotBackdrop) copilotBackdrop.addEventListener("click", () => toggleCopilotDrawer(false));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && copilotDrawer && !copilotDrawer.classList.contains("hidden")) {
      toggleCopilotDrawer(false);
    }
  });

  const byokBox = document.getElementById("byok-box");
  const byokInput = document.getElementById("byok-gemini-key");
  const btnClearByok = document.getElementById("btn-clear-byok");
  if (byokInput) {
    byokInput.value = sessionStorage.getItem("vs_byok_gemini_key") || "";
    byokInput.addEventListener("input", () => {
      const val = byokInput.value.trim();
      if (val) sessionStorage.setItem("vs_byok_gemini_key", val);
      else sessionStorage.removeItem("vs_byok_gemini_key");
      if (copilotLiveSearch) {
        const hasKey = Boolean(val);
        copilotLiveSearch.disabled = !hasKey && copilotLiveSearch.dataset.super !== "1";
        if (copilotLiveSearch.disabled) copilotLiveSearch.checked = false;
      }
    });
  }
  if (btnClearByok && byokInput) {
    btnClearByok.addEventListener("click", () => {
      byokInput.value = "";
      sessionStorage.removeItem("vs_byok_gemini_key");
      if (copilotLiveSearch && copilotLiveSearch.dataset.super !== "1") {
        copilotLiveSearch.disabled = true;
        copilotLiveSearch.checked = false;
      }
      showToast("BYOK Gemini key cleared from session");
    });
  }

  async function submitGlobalCopilotPrompt(text) {
    if (!copilotOutput) return;
    if (copilotError) copilotError.textContent = "";
    await withButtonBusy(btnCopilotAsk, t("busy_analyzing"), async () => {
      copilotOutput.classList.remove("hidden");
      copilotOutput.innerHTML = '<span class="loading-inline"><span class="spinner" aria-hidden="true"></span> Running multi-agent tools...</span>';
      try {
        const res = await apiFetch("/api/copilot/ask", {
          method: "POST",
          body: JSON.stringify({
            prompt: text,
            tax_slab_pct: Number((document.getElementById("lump_tax_slab") || {}).value || 20),
            include_live_search: Boolean(copilotLiveSearch && copilotLiveSearch.checked),
            byok_gemini_key: sessionStorage.getItem("vs_byok_gemini_key") || "",
          }),
        });
        renderCopilotResult(copilotOutput, res.copilot);
        showToast("Copilot analysis ready");
      } catch (err) {
        copilotOutput.classList.add("hidden");
        if (copilotError) copilotError.textContent = err.message || "Enter a question for the copilot.";
      }
    });
  }

  if (copilotForm && copilotPrompt) {
    copilotForm.addEventListener("submit", (e) => {
      e.preventDefault();
      submitGlobalCopilotPrompt(copilotPrompt.value);
    });
    document.querySelectorAll(".copilot-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        copilotPrompt.value = chip.dataset.cp || "";
        submitGlobalCopilotPrompt(copilotPrompt.value);
      });
    });
  }

  const i18n = window.VS_I18N || { getLang: () => "en", setLang: () => {}, t: (k) => k, applyTranslations: () => {} };
  const t = (k) => i18n.t(k);
  // Fill {name} placeholders so word order can differ per language.
  const tpl = (k, vars = {}) => t(k).replace(/\{(\w+)\}/g, (_, n) => (vars[n] !== undefined ? vars[n] : `{${n}}`));

  // Server-written sentences (equity analysis, DICGC notes) are matched to their fixed shape and
  // rebuilt from translations. Anything that does not match is shown as the server wrote it.
  const SV_RULES = [
    [/^High Sector Concentration: (.+) is ([\d.]+)% of equity/, "sv_sec_conc", ["s", "p"]],
    [/^Abnormal Sector Skew: (.+) is ([\d.]+)% of your equity/, "sv_sec_skew", ["s", "p"]],
    [/^Safety Cushion Alert: Equities form ([\d.]+)% of your combined (\S+) wealth/, "sv_cushion", ["p", "w"]],
    [/^Single-Stock Concentration: (\S+) is ([\d.]+)% of equity/, "sv_stock_conc", ["s", "p"]],
    [/^Single-Stock Skew: (\S+) is ([\d.]+)% of equity/, "sv_stock_skew", ["s", "p"]],
    [/^Drawdown Alert: (\S+) is down (-?[\d.]+)% \((.+?)\) /, "sv_drawdown", ["s", "p", "a"]],
    [/^Outsized Gain: (\S+) is up \+?([\d.]+)%/, "sv_gain", ["s", "p"]],
    [/^Tax Window: (\S+) reaches LTCG .* in (\d+) day/, "sv_taxwin", ["s", "n"]],
    [/^Tax-Harvesting Window: You hold (\S+) in LTCG gains; up to (\S+) can/, "sv_harvest", ["a", "b"]],
    [/^Equity-to-FD Safety Bridge: Sweeping ~(\S+) of/, "sv_bridge", ["a"]],
    [/^Wealth Mix Balanced/, "sv_balanced", []],
    [/^Goal Alignment Applied: Reviewed against your objective \S+ "(.*)"\.?$/, "sv_goal", ["g"]],
    [/^Rebalance \/ Harvest LTCG/, "sv_cue_rebal", []],
    [/^Profit-Lock Watch/, "sv_cue_lock", []],
    [/^Drawdown & Earnings Review/, "sv_cue_draw", []],
    [/^Wait (\d+)d for LTCG Tax Rate/, "sv_cue_wait", ["n"]],
    [/^Monitor Quarterly Disclosures/, "sv_cue_mon", []],
    [/^\+([\d.]+)% LTCG eligible .*overweight ([\d.]+)%/, "sv_why_rebal", ["p", "w"]],
    [/^Strong \+([\d.]+)% long-term gain/, "sv_why_lock", ["p"]],
    [/^Down (-?[\d.]+)% vs cost/, "sv_why_draw", ["p"]],
    [/^Currently STCG .*holding (\d+) more day/, "sv_why_wait", ["n"]],
    [/^Balanced weight; watch next quarterly/, "sv_why_mon", []],
    [/^LTCG \(>=1Y\)$/, "sv_ltcg", []],
    [/^STCG \(<1Y\)$/, "sv_stcg", []],
    [/^Orchestrator Agent:/, "sv_tr_orch", []],
    [/^Deposit Risk Agent:/, "sv_tr_dep", []],
    [/^Equity Quant & Tax Agent:/, "sv_tr_eq", []],
    [/^Equity Holdings \((\d+) stocks\): Value (\S+) \(Unrealized P&L (\S+) \/ ([+\-\d.]+)%\), ([\d.]+)% of combined/, "sv_eqh", ["n", "v", "g", "p", "w"]],
    [/^FD\/RD Portfolio: (\d+) tracked deposit\(s\), projected maturity (\S+)\./, "sv_fdp", ["n", "a"]],
    [/^(.+?) at (.+?): combined maturity exposure \((.+?)\) exceeds/, "sv_dicgc", ["h", "b", "a"]],
  ];
  const SV_SECTORS = { "Banking": "bank", "IT Services": "it", "Energy & Telecom": "enrg_tel", "Energy": "enrg", "Power": "pwr", "Telecom": "tel", "Auto": "auto", "Pharma": "pharma", "FMCG": "fmcg", "Diversified": "div" };
  const svText = (msg) => {
    const m0 = String(msg == null ? "" : msg);
    for (const [re, key, names] of SV_RULES) {
      const m = re.exec(m0);
      if (m) {
        const vars = {};
        names.forEach((n, i) => { vars[n] = m[i + 1]; });
        if (vars.h) vars.h = svHolder(vars.h);
        if (key === "sv_why_draw") vars.p = String(vars.p).replace("-", "");
        return tpl(key, vars);
      }
    }
    return m0;
  };
  const SV_HOLD = { self: "hold_self", spouse: "hold_spouse", parent: "hold_parent", child: "hold_child" };
  const svHolder = (n) => (SV_HOLD[String(n).trim().toLowerCase()] ? t(SV_HOLD[String(n).trim().toLowerCase()]) : n);
  const svSector = (name) => (SV_SECTORS[name] ? t("sv_sec_" + SV_SECTORS[name]) : name);
  const svMaturity = (a) => {
    const amt = (/\((₹[^)]*)\)/.exec(a.message || "") || [])[1] || "";
    const who = `${svHolder(a.holder_name)} • ${a.bank_name} ${a.deposit_type}${amt ? " (" + amt + ")" : ""}`;
    const key = a.stage === "MATURED" ? "sv_al_matured" : a.stage === "URGENT_5_DAY" ? (a.days_to_maturity === 1 ? "sv_al_urgent_one" : "sv_al_urgent") : "sv_al_notice";
    return tpl(key, { who, n: Math.max(0, a.days_to_maturity) });
  };
  const dateLocale = () => ({ hi: "hi-IN", kn: "kn-IN" }[i18n.getLang()] || "en-IN");

  i18n.applyTranslations();

  function trackEvent(eventName, meta = {}) {
    if (localStorage.getItem("dl_analytics_consent") !== "yes") return;
    apiFetch("/api/analytics", {
      method: "POST",
      body: JSON.stringify({ event_name: eventName, page_path: pagePath, meta }),
    }).catch(() => {});
  }

  // Cookie Consent Banner
  const cookieBanner = document.getElementById("cookie-banner");
  const consentStored = localStorage.getItem("dl_analytics_consent");
  if (cookieBanner && !consentStored) {
    cookieBanner.classList.remove("hidden");
  }
  const btnCookieAccept = document.getElementById("btn-cookie-accept");
  const btnCookieEssential = document.getElementById("btn-cookie-essential");
  if (btnCookieAccept) {
    btnCookieAccept.addEventListener("click", async () => {
      localStorage.setItem("dl_analytics_consent", "yes");
      cookieBanner.classList.add("hidden");
      await apiFetch("/api/consent", { method: "POST", body: JSON.stringify({ consent_analytics: true }) }).catch(() => {});
      trackEvent("page_view_consent");
    });
  }
  if (btnCookieEssential) {
    btnCookieEssential.addEventListener("click", async () => {
      localStorage.setItem("dl_analytics_consent", "no");
      cookieBanner.classList.add("hidden");
      await apiFetch("/api/consent", { method: "POST", body: JSON.stringify({ consent_analytics: false }) }).catch(() => {});
    });
  }

  // Persistent Top-Right User Identity Bar & Global Sign-Out
  const globalUserBar = document.getElementById("global-user-bar");
  const globalLogoutBtn = document.getElementById("global-logout-btn");
  let onAccountRefreshHook = null;
  let lastSessionSnapshot = null;
  let sharedSessionPromise = null;

  function getSessionSnapshot(forceRefresh = false) {
    if (forceRefresh || !sharedSessionPromise) {
      sharedSessionPromise = apiFetch("/api/session", { method: "GET" })
        .then((data) => {
          applyGlobalUserBar(data);
          return data;
        })
        .catch((err) => {
          sharedSessionPromise = null;
          throw err;
        });
    }
    return sharedSessionPromise;
  }

  function applyGlobalUserBar(sess) {
    lastSessionSnapshot = sess;
    if (!globalUserBar) return;
    const u = sess && sess.current_user;
    if (u) {
      globalUserBar.innerHTML = `<span class="user-dot auth" aria-hidden="true"></span><strong>${esc(u.display_name)}</strong> <span class="top-handle">@${esc(u.username)}</span> <span class="top-role-badge">${esc(u.role)}</span>`;
      if (globalLogoutBtn) {
        globalLogoutBtn.textContent = t("btn_sign_out");
        globalLogoutBtn.classList.remove("hidden");
      }
    } else {
      globalUserBar.innerHTML = `<span class="user-dot guest" aria-hidden="true"></span><span>${esc(t("guest_mode"))} · <a href="/account">${esc(t("signin_register"))}</a></span>`;
      if (globalLogoutBtn) globalLogoutBtn.classList.add("hidden");
    }
  }

  window.addEventListener("vs:lang-changed", () => {
    if (lastSessionSnapshot) applyGlobalUserBar(lastSessionSnapshot);
  });

  if (globalLogoutBtn) {
    globalLogoutBtn.addEventListener("click", async () => {
      try {
        const res = await apiFetch("/api/auth/logout", { method: "POST", body: "{}" });
        updateCsrfToken(res.csrf_token);
        sharedSessionPromise = null;
        if (onAccountRefreshHook) {
          await onAccountRefreshHook();
        } else {
          window.location.reload();
        }
      } catch (_) {}
    });
  }

  if (globalUserBar && pagePath !== "/account" && pagePath !== "/") {
    getSessionSnapshot().catch(() => {});
  }

  // ======================== RATES PAGE LOGIC ========================
  const ratesTable = document.getElementById("rates-table");
  if (ratesTable) {
    const TENURES = [6, 12, 24, 36, 60];
    const state = { kind: "fd", who: "reg", tier: "", shift: null };
    let allRates = [];
    const tbody = ratesTable.querySelector("tbody");
    const simForm = document.getElementById("simulate-rate-form");
    const simStatus = document.getElementById("sim-status");
    const prevBar = document.getElementById("rt-preview-badge");
    const prevText = document.getElementById("rt-preview-text");
    const fieldFor = () => (state.kind === "fd" ? (state.who === "sen" ? "senior_fd_rate" : "fd_rate") : state.who === "sen" ? "senior_rd_rate" : "rd_rate");
    const bankLabel = (n) => {
      const abbr = String(n).match(/\(([^)]+)\)/);
      if (abbr) return abbr[1];
      return String(n).replace(/ Small Finance Bank$/i, " SFB").replace(/ Mahindra Bank$/i, "").replace(/ Bank$/i, "");
    };
    const clampRate = (v) => Math.round(Math.max(state.who === "sen" ? 3.5 : 3.0, Math.min(state.who === "sen" ? 11.5 : 11.0, v)) * 100) / 100;

    function buildBanks() {
      const banks = new Map();
      allRates.forEach((r) => {
        if (!banks.has(r.bank_id)) banks.set(r.bank_id, { id: r.bank_id, name: r.bank_name, tier: r.tier, cells: {}, special: [] });
        const b = banks.get(r.bank_id);
        if (r.is_special_tenure) b.special.push(r);
        else b.cells[r.tenure_months] = r;
      });
      return [...banks.values()];
    }

    function renderRates() {
      const field = fieldFor();
      let banks = buildBanks().filter((b) => !state.tier || b.tier === state.tier);
      if (!banks.length) {
        tbody.innerHTML = `<tr><td colspan="6" class="muted">${esc(t("rx_none"))}</td></tr>`;
        return;
      }
      const val = (b, m) => {
        const row = b.cells[m];
        if (!row) return null;
        const base = Number(row[field]);
        return state.shift && state.shift.bank === b.id ? clampRate(base + state.shift.bps / 100) : base;
      };
      banks.sort((x, y) => (val(y, 12) || 0) - (val(x, 12) || 0) || x.name.localeCompare(y.name));
      const best = {};
      TENURES.forEach((m) => { best[m] = Math.max(...banks.map((b) => val(b, m) || 0)); });
      tbody.innerHTML = banks
        .map((b) => {
          const shifted = state.shift && state.shift.bank === b.id;
          const tds = TENURES.map((m) => {
            const v = val(b, m);
            if (v === null) return '<td class="muted">&mdash;</td>';
            const isBest = v === best[m];
            return `<td class="tabular-nums${isBest ? " best" : ""}${shifted ? " shifted" : ""}">${v.toFixed(2)}%${isBest ? `<span class="sr-only"> ${esc(t("rx_best"))}</span>` : ""}</td>`;
          }).join("");
          return `<tr class="${shifted ? "is-preview" : ""}"><th scope="row"><span class="rt-bank">${esc(bankLabel(b.name))}</span><small class="muted">${esc(t("rx_tier_" + ({ PSU: "psu", PRIVATE: "pvt", SFB: "sfb" }[b.tier] || "pvt")))}</small></th>${tds}</tr>`;
        })
        .join("");

      const specials = banks.flatMap((b) => b.special.map((r) => ({ b, r }))).sort((x, y) => Number(y.r[field]) - Number(x.r[field]));
      const sp = document.getElementById("rt-special");
      const spl = document.getElementById("rt-special-list");
      if (specials.length) {
        sp.classList.remove("hidden");
        spl.innerHTML = specials.map(({ b, r }) => `<li><strong>${esc(bankLabel(b.name))}</strong> ${esc(r.tenure_label)}: <span class="tabular-nums">${Number(r[field]).toFixed(2)}%</span></li>`).join("");
      } else {
        sp.classList.add("hidden");
      }
      const stamp = allRates.map((r) => r.updated_at).filter(Boolean).sort().pop();
      const up = document.getElementById("rt-updated");
      if (up && stamp) up.textContent = tpl("rx_updated", { date: new Date(stamp).toLocaleDateString(dateLocale(), { day: "numeric", month: "short", year: "numeric" }) });
    }

    function renderPreviewBar() {
      if (!state.shift) { prevBar.classList.add("hidden"); return; }
      const sel = document.getElementById("sim-bank");
      const name = sel ? sel.options[sel.selectedIndex].text : "";
      prevBar.classList.remove("hidden");
      prevText.textContent = tpl("rx_prev_on", { bank: name, bps: `${state.shift.bps > 0 ? "+" : ""}${state.shift.bps}` });
    }

    async function loadRates() {
      tbody.innerHTML = `<tr><td colspan="6" class="muted">${esc(t("rx_loading"))}</td></tr>`;
      try {
        const data = await apiFetch("/api/rates?page=1&page_size=100", { method: "GET" });
        allRates = data.rates || [];
        renderRates();
      } catch (err) {
        tbody.innerHTML = `<tr><td colspan="6" class="muted">${esc(t("rx_err"))}</td></tr>`;
      }
    }

    document.querySelectorAll(".rt-controls .seg").forEach((seg) => {
      seg.addEventListener("click", (e) => {
        const btn = e.target.closest(".seg-btn");
        if (!btn) return;
        seg.querySelectorAll(".seg-btn").forEach((b) => { b.classList.toggle("active", b === btn); b.setAttribute("aria-pressed", b === btn ? "true" : "false"); });
        state[seg.dataset.seg] = btn.dataset.val;
        renderRates();
      });
    });

    document.getElementById("rt-preview-clear").addEventListener("click", () => {
      state.shift = null;
      simStatus.classList.add("hidden");
      renderPreviewBar();
      renderRates();
    });

    window.addEventListener("vs:lang-changed", () => { renderRates(); renderPreviewBar(); });
    loadRates();

    // Preview is always a dry run, for everyone (guests and admins alike).
    if (simForm) {
      simForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const submitBtn = simForm.querySelector('button[type="submit"]');
        await withButtonBusy(submitBtn, t("busy_updating"), async () => {
          const bankId = document.getElementById("sim-bank").value;
          const deltaBps = Number(document.getElementById("sim-delta").value);
          const res = await apiFetch("/api/rates/simulate", { method: "POST", body: JSON.stringify({ bank_id: bankId, delta_bps: deltaBps }) });
          const s = res.simulation;
          state.shift = { bank: bankId, bps: deltaBps };
          simStatus.classList.remove("hidden");
          simStatus.textContent = tpl("rx_prev_result", { bank: bankLabel(s.bank_name), rate: Number(s.new_peak_fd_rate).toFixed(2) }) +
            (s.alerts_triggered > 0 ? " " + tpl("rx_prev_alerts", { n: s.alerts_triggered }) : "");
          renderPreviewBar();
          renderRates();
        });
      });
    }

    // Publishing is a separate, admin-only action with an explicit confirmation.
    const admForm = document.getElementById("admin-rate-form");
    const admConfirm = document.getElementById("adm-confirm");
    const admBtn = document.getElementById("adm-publish");
    if (admConfirm) admConfirm.addEventListener("change", () => { admBtn.disabled = !admConfirm.checked; });
    getSessionSnapshot().then((sess) => {
      const box = document.getElementById("admin-rate-box");
      if (box && sess.current_user && isAdminRole(sess.current_user.role)) box.classList.remove("hidden");
    }).catch(() => {});
    if (admForm) {
      admForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (!admConfirm.checked) return;
        await withButtonBusy(admBtn, t("busy_updating"), async () => {
          const res = await apiFetch("/api/admin/rates/update", {
            method: "POST",
            body: JSON.stringify({ bank_id: document.getElementById("adm-bank").value, delta_bps: Number(document.getElementById("adm-delta").value) }),
          });
          const s = res.published;
          const st = document.getElementById("adm-status");
          st.classList.remove("hidden");
          st.textContent = tpl("rx_adm_done", { bank: bankLabel(s.bank_name), bps: `${s.delta_bps > 0 ? "+" : ""}${s.delta_bps}`, rate: Number(s.new_peak_fd_rate).toFixed(2), n: s.alerts_triggered });
          admConfirm.checked = false;
          admBtn.disabled = true;
          state.shift = null;
          renderPreviewBar();
          await loadRates();
        });
      });
    }
    return;
  }

  // ======================== PORTFOLIO PAGE LOGIC ========================
  const portfolioForm = document.getElementById("portfolio-form");
  if (portfolioForm) {
    const portList = document.getElementById("portfolio-list");
    const portKpis = document.getElementById("portfolio-summary-kpis");
    const portDicgc = document.getElementById("portfolio-dicgc-box");
    const portAlerts = document.getElementById("portfolio-alerts-banner");
    const portPolicy = document.getElementById("port-policy-select");
    const portPager = document.getElementById("portfolio-pager");
    const startInput = document.getElementById("dep_start");
    let currPortPage = 1;
    const matInput = document.getElementById("dep_maturity");
    if (startInput && !startInput.value) startInput.value = new Date().toISOString().slice(0, 10);
    if (matInput && !matInput.value) {
      const dt = new Date();
      dt.setDate(dt.getDate() + 20);
      matInput.value = dt.toISOString().slice(0, 10);
    }

    const fmtDay = (iso) => {
      const dt = new Date(`${iso}T00:00:00`);
      return Number.isNaN(dt.getTime()) ? String(iso) : dt.toLocaleDateString(dateLocale(), { day: "numeric", month: "short", year: "numeric" });
    };
    const daysLabel = (n) => (n <= 0 ? t("dep_matured") : n === 1 ? t("dep_days_one") : tpl("dep_days_other", { n }));
    const daysBare = (n) => (n <= 0 ? t("dep_matured") : n === 1 ? t("dep_bare_one") : tpl("dep_bare_other", { n }));
    const stageOf = (d) =>
      d.alert_stage === "URGENT_5_DAY" || d.alert_stage === "MATURED" || d.days_to_maturity <= 5
        ? "urgent"
        : d.alert_stage === "NOTICE_1_MONTH" || d.days_to_maturity <= 30
        ? "notice"
        : "active";
    const shortBank = (n) => { const m = String(n).match(/\(([^)]+)\)/); return m ? m[1] : String(n).replace(/ (Small Finance )?Bank.*$/i, ""); };

    // Timeline of maturities. A square-root scale keeps deposits that mature within days of
    // each other readable next to ones that mature in a year or two.
    function renderRunway(deposits) {
      const runway = document.getElementById("port-runway");
      if (!runway) return;
      if (!deposits.length) {
        runway.classList.add("hidden");
        runway.innerHTML = "";
        return;
      }
      const maxDays = Math.max(90, ...deposits.map((d) => Math.max(0, d.days_to_maturity)));
      const pos = (days) => Math.min(1, Math.sqrt(Math.max(0, days) / maxDays)) * 100;
      const ticks = [[0, "dep_tick_today"], [30, "dep_tick_1m"], [180, "dep_tick_6m"], [365, "dep_tick_1y"], [730, "dep_tick_2y"]].filter(([n]) => n <= maxDays);
      const sorted = deposits.slice().sort((x, y) => x.days_to_maturity - y.days_to_maturity);
      runway.setAttribute("aria-label", t("dep_runway_aria"));
      runway.classList.remove("hidden");
      runway.innerHTML = `
        <div class="runway-track">
          ${ticks.map(([n, key]) => `<span class="runway-tick" data-pos="${pos(n).toFixed(2)}"><i></i>${esc(t(key))}</span>`).join("")}
          ${sorted
            .map(
              (d, i) => `<button type="button" class="runway-dot stage-${stageOf(d)} ${i % 2 ? "flip" : ""}" data-pos="${pos(d.days_to_maturity).toFixed(2)}" data-dep-jump="${d.id}"
                aria-label="${esc(d.bank_name)} ${esc(d.deposit_type)}, ${esc(daysLabel(d.days_to_maturity))}, ${esc(tpl("dep_matures_on", { date: fmtDay(d.maturity_date) }))}">
                <span class="runway-pin"></span>
                <span class="runway-label">${esc(shortBank(d.bank_name))} ${esc(d.deposit_type)}</span>
              </button>`
            )
            .join("")}
        </div>`;
      // CSP forbids inline style attributes; positioning through the DOM API is allowed.
      runway.querySelectorAll("[data-pos]").forEach((el) => { el.style.left = `${el.dataset.pos}%`; });
      runway.querySelectorAll("[data-dep-jump]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const row = portList.querySelector(`[data-dep-row="${btn.dataset.depJump}"]`);
          if (!row) return;
          row.open = true;
          row.scrollIntoView({ block: "center", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
          const sum = row.querySelector("summary");
          if (sum) sum.focus({ preventScroll: true });
        });
      });
    }

    function renderPortfolio(portfolio) {
      const s = portfolio.summary;
      const deposits = (portfolio.deposits || []).slice().sort((x, y) => x.days_to_maturity - y.days_to_maturity);

      // Summary band
      const heroNum = document.getElementById("port-hero-number");
      const heroCap = document.getElementById("port-hero-caption");
      const nextEl = document.getElementById("port-next");
      const nextNote = document.getElementById("port-next-note");
      const actEl = document.getElementById("port-action");
      const actNote = document.getElementById("port-action-note");
      heroCap.removeAttribute("data-i18n");
      if (s.total_deposits > 0) {
        heroNum.textContent = formatINR(s.total_estimated_maturity_inr);
        heroCap.textContent = s.total_deposits === 1 ? t("dep_count_one") : tpl("dep_count_other", { n: s.total_deposits });
        const nx = deposits[0];
        nextEl.textContent = nx ? daysBare(nx.days_to_maturity) : "—";
        nextNote.textContent = nx ? `${shortBank(nx.bank_name)} ${nx.deposit_type}, ${fmtDay(nx.maturity_date)}` : "";
        const due = s.urgent_5_day_count + s.notice_1_month_count;
        actEl.textContent = String(due);
        actNote.textContent = due
          ? tpl("dep_due_split", { u: s.urgent_5_day_count, m: s.notice_1_month_count })
          : t("dep_due_none");
      } else {
        heroNum.textContent = "₹—";
        heroCap.textContent = t("dep_none");
        nextEl.textContent = "—";
        nextNote.textContent = "";
        actEl.textContent = "—";
        actNote.textContent = "";
      }

      // Rail: what is coming up
      if (portfolio.maturity_alerts && portfolio.maturity_alerts.length) {
        portAlerts.classList.remove("hidden");
        portAlerts.innerHTML = `<h3 class="rail-h">${esc(t("dep_coming_up"))}</h3><ul class="rail-list">${portfolio.maturity_alerts
          .map((a) => `<li>${esc(svMaturity(a))}</li>`)
          .join("")}</ul>`;
      } else {
        portAlerts.classList.add("hidden");
        portAlerts.innerHTML = "";
      }

      if (portfolio.dicgc_warnings && portfolio.dicgc_warnings.length) {
        portDicgc.innerHTML = portfolio.dicgc_warnings.map((w) => `<p class="rail-warn">${esc(svText(w))}</p>`).join("") +
          `<p class="muted rail-fine">${esc(t("dep_dicgc_fine"))}</p>`;
      } else {
        portDicgc.innerHTML = s.total_deposits > 0 ? `<p class="rail-ok">${esc(t("port_dicgc_ok"))}</p>` : `<p class="muted">${esc(t("dep_dicgc_add"))}</p>`;
      }

      renderRunway(deposits);

      if (!deposits.length) {
        portList.innerHTML = `<div class="dep-empty">
          <p><strong>${esc(t("dep_empty_h"))}</strong></p>
          <p class="muted">${esc(t("dep_empty_p"))}</p>
          <button type="button" class="btn btn-primary" data-open-add>${esc(t("dep_add"))}</button>
        </div>`;
        portList.querySelectorAll("[data-open-add]").forEach((b) => b.addEventListener("click", openAddDeposit));
        return;
      }

      portList.innerHTML = deposits
        .map((d) => {
          const re = d.reinvestment_plan;
          const stage = stageOf(d);
          const amt = d.deposit_type === "RD" ? `₹${Number(d.principal_or_monthly_inr).toLocaleString("en-IN")}${t("dep_monthly")}` : formatINR(d.principal_or_monthly_inr);
          return `<details class="dep-row stage-${stage}" data-dep-row="${d.id}">
            <summary>
              <span class="dep-chip stage-${stage}">${esc(daysLabel(d.days_to_maturity))}</span>
              <span class="dep-who">
                <strong>${esc(d.bank_name)} <span class="dep-type">${esc(d.deposit_type)}</span></strong>
                <small>${esc(svHolder(d.holder_name))}${d.holder_is_senior ? " (60+)" : ""} · ${esc(tpl("dep_meta", { amt, rate: Number(d.interest_rate_pct).toFixed(2) }))}${d.auto_renew ? ` · ${esc(t("dep_auto_on"))}` : ""}</small>
              </span>
              <span class="dep-date">${esc(fmtDay(d.maturity_date))}</span>
              <span class="dep-val tabular-nums">${formatINR(d.estimated_maturity_inr)}</span>
            </summary>
            <div class="dep-body">
              ${d.notes ? `<p class="dep-note">${esc(d.notes)}</p>` : ""}
              <p class="dep-next"><strong>${esc(t("dep_rollover"))}</strong> ${esc(re.summary)}</p>
              <ul class="exec-steps-list steps-plain">${re.steps.map((st) => `<li>${esc(st)}</li>`).join("")}</ul>
              <div class="dep-actions">
                <button type="button" class="btn btn-secondary btn-sm btn-ics-dep" data-dep-idx="${d.id}">${esc(t("dep_ics"))}</button>
                <button type="button" class="btn btn-link btn-sm btn-del-dep" data-dep-id="${d.id}">${esc(t("port_btn_remove"))}</button>
              </div>
            </div>
          </details>`;
        })
        .join("");
      // Open the most urgent deposit by default so the page leads with what needs doing.
      const first = portList.querySelector(".dep-row.stage-urgent, .dep-row.stage-notice");
      if (first) first.open = true;

      portList.querySelectorAll(".btn-ics-dep").forEach((btn) => {
        btn.addEventListener("click", () => {
          const dep = (portfolio.deposits || []).find((x) => Number(x.id) === Number(btn.dataset.depIdx));
          if (!dep) return;
          const dt = String(dep.maturity_date || "").replace(/-/g, "");
          if (!dt) return;
          const ics = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//VaultStep//FD-RD Maturity//EN",
            "BEGIN:VEVENT",
            `UID:vaultstep-dep-${dep.id}@vaultstep.app`,
            `DTSTART;VALUE=DATE:${dt}`,
            `SUMMARY:VaultStep Maturity: ${dep.bank_name} ${dep.deposit_type} (${formatINR(dep.estimated_maturity_inr)})`,
            `DESCRIPTION:Holder: ${dep.holder_name}. Turn off auto-renew if reinvesting at higher rates.`,
            "BEGIN:VALARM",
            "TRIGGER:-P30D",
            "ACTION:DISPLAY",
            "DESCRIPTION:1-Month Maturity Notice — compare FD/RD rates on VaultStep",
            "END:VALARM",
            "BEGIN:VALARM",
            "TRIGGER:-P5D",
            "ACTION:DISPLAY",
            "DESCRIPTION:5-Day Urgent Maturity Alert — check auto-renew status",
            "END:VALARM",
            "END:VEVENT",
            "END:VCALENDAR",
          ].join("\r\n");
          const blob = new Blob([ics], { type: "text/calendar;charset=utf-8" });
          const url = URL.createObjectURL(blob);
          const a = document.createElement("a");
          a.href = url;
          a.download = `VaultStep-${String(dep.bank_id || "deposit")}-Maturity.ics`;
          document.body.appendChild(a);
          a.click();
          a.remove();
          URL.revokeObjectURL(url);
          showToast(`${t("dep_ics_done")} ✓`);
        });
      });

      portList.querySelectorAll(".btn-del-dep").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await apiFetch("/api/portfolio/delete", {
            method: "POST",
            body: JSON.stringify({ deposit_id: Number(btn.dataset.depId) }),
          });
          await loadPortfolio(currPortPage);
        });
      });
      renderPager(portPager, portfolio.pagination, (p) => loadPortfolio(p));
    }

    const addDepDialog = document.getElementById("add-dep-dialog");
    function openAddDeposit() {
      if (addDepDialog && typeof addDepDialog.showModal === "function" && !addDepDialog.open) addDepDialog.showModal();
    }
    const btnOpenAdd = document.getElementById("btn-open-add-dep");
    if (btnOpenAdd) btnOpenAdd.addEventListener("click", openAddDeposit);
    const btnCloseAdd = document.getElementById("btn-close-add-dep");
    if (btnCloseAdd) btnCloseAdd.addEventListener("click", () => addDepDialog && addDepDialog.close());
    if (addDepDialog) {
      addDepDialog.addEventListener("click", (e) => {
        if (e.target === addDepDialog) addDepDialog.close();
      });
    }

    let portAbortCtrl = null;
    let portReqSeq = 0;

    async function loadPortfolio(page = currPortPage) {
      currPortPage = page;
      if (portAbortCtrl) portAbortCtrl.abort();
      portAbortCtrl = new AbortController();
      const mySeq = ++portReqSeq;
      if (portList) {
        portList.innerHTML = `<p class="muted loading-inline"><span class="spinner" aria-hidden="true"></span> ${esc(t("dep_loading"))}</p>`;
      }
      const pol = portPolicy ? portPolicy.value : "RATE_CUT_EXPECTED";
      const params = new URLSearchParams({
        policy: pol,
        lang: i18n.getLang(),
        page: String(page),
        page_size: "6",
      });
      try {
        const res = await apiFetch(`/api/portfolio?${params.toString()}`, { method: "GET", signal: portAbortCtrl.signal });
        if (mySeq !== portReqSeq) return;
        renderPortfolio(res.portfolio);
      } catch (err) {
        if (err && err.name === "AbortError") return;
        throw err;
      }
    }

    portfolioForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("portfolio-form-error");
      const submitBtn = portfolioForm.querySelector('button[type="submit"]');
      errBox.classList.add("hidden");
      portfolioForm.querySelectorAll(".field-error").forEach((el) => (el.textContent = ""));
      await withButtonBusy(submitBtn, t("busy_saving"), async () => {
        try {
          await apiFetch("/api/portfolio", {
            method: "POST",
            body: JSON.stringify({
              holder_name: document.getElementById("dep_holder_name").value,
              holder_is_senior: document.getElementById("dep_senior").checked,
              bank_id: document.getElementById("dep_bank_id").value,
              deposit_type: document.getElementById("dep_type").value,
              principal_or_monthly_inr: Number(document.getElementById("dep_amount").value),
              interest_rate_pct: Number(document.getElementById("dep_rate").value),
              start_date: document.getElementById("dep_start").value,
              maturity_date: document.getElementById("dep_maturity").value,
              auto_renew: document.getElementById("dep_auto_renew").checked,
              notes: document.getElementById("dep_notes").value,
            }),
          });
          await loadPortfolio(1);
          if (addDepDialog && addDepDialog.open) addDepDialog.close();
        } catch (err) {
          errBox.textContent = err.message || "Check deposit fields.";
          errBox.classList.remove("hidden");
          if (err.fieldErrors) {
            Object.entries(err.fieldErrors).forEach(([f, msg]) => {
              const sp = portfolioForm.querySelector(`[data-err="${f}"]`);
              if (sp) sp.textContent = msg;
            });
          }
        }
      });
    });

    const btnSamplePort = document.getElementById("btn-load-sample-portfolio");
    btnSamplePort.addEventListener("click", async () => {
      await withButtonBusy(btnSamplePort, t("busy_loading"), async () => {
        await apiFetch("/api/portfolio/sample", { method: "POST", body: "{}" });
        await loadPortfolio(1);
      });
    });
    if (portPolicy) portPolicy.addEventListener("change", () => loadPortfolio(currPortPage));
    window.addEventListener("vs:lang-changed", () => loadPortfolio(currPortPage));

    loadPortfolio(1);
    // Equity used to be a tab on this page; keep old ?tab=equity links working.
    if (new URLSearchParams(window.location.search).get("tab") === "equity") {
      window.location.replace("/equity");
    }
    return;
  }

  // ======================== EQUITY PAGE LOGIC ========================
  const eqForm = document.getElementById("equity-upload-form");
  if (eqForm) {
    const eqFileInput = document.getElementById("equity-file");
    const eqGoalInput = document.getElementById("equity-goal");
    const eqLiveSearch = document.getElementById("equity-live-search");
    const eqAutoMonitor = document.getElementById("equity-auto-monitor");
    const eqErr = document.getElementById("equity-error");
    const eqAbnBanner = document.getElementById("equity-abnormal-banner");
    const eqKpis = document.getElementById("equity-kpis");
    const eqSectors = document.getElementById("equity-sectors");
    const eqInsights = document.getElementById("equity-insights");
    const eqCopilotBox = document.getElementById("equity-copilot-box");
    const eqList = document.getElementById("equity-holdings");
    const eqLayout = document.getElementById("equity-layout");
    const eqEmpty = document.getElementById("equity-empty");
    const eqDialog = document.getElementById("upload-eq-dialog");
    let lastEquity = null;

    function openEqUpload() {
      if (eqDialog && typeof eqDialog.showModal === "function" && !eqDialog.open) eqDialog.showModal();
    }
    document.getElementById("btn-open-upload-eq")?.addEventListener("click", openEqUpload);
    document.querySelectorAll("[data-open-upload]").forEach((b) => b.addEventListener("click", openEqUpload));
    document.getElementById("btn-close-upload-eq")?.addEventListener("click", () => eqDialog && eqDialog.close());
    if (eqDialog) eqDialog.addEventListener("click", (e) => { if (e.target === eqDialog) eqDialog.close(); });

    const signed = (n) => `${n >= 0 ? "+" : ""}${formatINR(n)}`;
    const pct = (n) => `${n > 0 ? "+" : ""}${n}%`;

    // One stacked bar: share of the portfolio by sector (top four, the rest grouped).
    function renderSectors(holdings) {
      const bySector = new Map();
      holdings.forEach((h) => bySector.set(svSector(h.sector), (bySector.get(svSector(h.sector)) || 0) + (Number(h.weight_pct) || 0)));
      const ranked = [...bySector.entries()].sort((x, y) => y[1] - x[1]);
      const top = ranked.slice(0, 4);
      const rest = ranked.slice(4).reduce((sum, [, w]) => sum + w, 0);
      if (rest > 0) top.push([t("eq_other"), rest]);
      eqSectors.classList.remove("hidden");
      eqSectors.innerHTML = `
        <h2 class="eq-sectors-h">${esc(t("eq_sectors_h"))}</h2>
        <div class="sector-bar" role="img" aria-label="${esc(top.map(([n, w]) => `${n} ${w.toFixed(1)}%`).join(", "))}">
          ${top.map(([n, w], i) => `<span class="sector-seg seg-${i + 1}" data-w="${w.toFixed(2)}" title="${esc(n)} ${w.toFixed(1)}%"></span>`).join("")}
        </div>
        <ul class="sector-legend">
          ${top.map(([n, w], i) => `<li><i class="dot seg-${i + 1}"></i>${esc(n)} <b>${w.toFixed(1)}%</b></li>`).join("")}
        </ul>`;
      eqSectors.querySelectorAll("[data-w]").forEach((el) => { el.style.width = `${el.dataset.w}%`; });
    }

    function renderEquityAnalysis(analysis) {
      if (!analysis || !eqKpis || !eqList) return;
      lastEquity = analysis;
      const s = analysis.summary || {};
      if (!s.holdings_count) {
        [eqKpis, eqSectors, eqLayout, eqAbnBanner, eqCopilotBox].forEach((el) => el && el.classList.add("hidden"));
        if (eqEmpty) eqEmpty.classList.remove("hidden");
        return;
      }
      if (eqEmpty) eqEmpty.classList.add("hidden");
      eqKpis.classList.remove("hidden");
      if (eqLayout) eqLayout.classList.remove("hidden");

      // Compact alert: a one-line bar that opens to the details.
      const abn = analysis.abnormal_alerts || [];
      if (eqAbnBanner) {
        if (abn.length) {
          eqAbnBanner.classList.remove("hidden");
          eqAbnBanner.innerHTML = `<summary>${esc(abn.length === 1 ? t("eq_unusual_one") : tpl("eq_unusual_other", { n: abn.length }))}</summary>
            <ul class="rail-list">${abn.map((a) => `<li>${esc(svText(a.message))}</li>`).join("")}</ul>`;
        } else {
          eqAbnBanner.classList.add("hidden");
        }
      }

      // Summary band: value, gain/loss, and how equity sits next to the person's FD/RD savings.
      const up = s.unrealized_pnl_inr >= 0;
      const eqShare = Number(s.equity_share_pct) || 0;
      const hasFd = (s.total_fd_rd_inr || 0) > 0;
      const stocks = s.holdings_count === 1 ? tpl("eq_stocks_one", { amt: formatINR(s.total_invested_inr) }) : tpl("eq_stocks_other", { n: s.holdings_count, amt: formatINR(s.total_invested_inr) });
      eqKpis.innerHTML = `
        <div class="ps-item">
          <span class="ps-label">${esc(t("eq_val"))}</span>
          <strong class="ps-value tabular-nums">${formatINR(s.total_equity_inr)}</strong>
          <span class="ps-note muted">${esc(stocks)}</span>
        </div>
        <div class="ps-item">
          <span class="ps-label">${esc(t("eq_gain"))}</span>
          <strong class="ps-value tabular-nums ${up ? "pnl-pos" : "pnl-neg"}">${signed(s.unrealized_pnl_inr)}</strong>
          <span class="ps-note muted">${esc(tpl("eq_gain_note", { pct: pct(s.unrealized_pnl_pct), lt: formatINR(s.ltcg_gain_inr), st: formatINR(s.stcg_gain_inr) }))}</span>
        </div>
        <div class="ps-item">
          <span class="ps-label">${esc(t("eq_mix"))}</span>
          ${hasFd
            ? `<strong class="ps-value tabular-nums">${eqShare}% / ${Math.round((100 - eqShare) * 10) / 10}%</strong>
               <span class="mix-bar" aria-hidden="true"><i data-w="${eqShare}"></i></span>
               <span class="ps-note muted">${esc(tpl("eq_mix_deposits", { amt: formatINR(s.total_fd_rd_inr) }))} <a href="/portfolio">${esc(t("eq_view_deposits"))}</a></span>`
            : `<strong class="ps-value">&mdash;</strong>
               <span class="ps-note muted">${esc(t("eq_mix_empty")).replace("{link}", `<a href="/portfolio">${esc(t("eq_add_deposits"))}</a>`)}</span>`}
        </div>`;
      eqKpis.querySelectorAll("[data-w]").forEach((el) => { el.style.width = `${el.dataset.w}%`; });

      renderSectors(analysis.holdings || []);

      // Rail: only what is worth acting on. Notes are folded away until wanted.
      const flags = analysis.risk_flags || [];
      const recs = analysis.recommendations || [];
      const sweep = s.suggested_fd_sweep_inr >= 25000
        ? `<section class="rail-block rail-bridge"><h3 class="rail-h">${esc(t("eq_lock_h"))}</h3>
             <p class="rail-fine">${esc(tpl("eq_lock_p", { amt: formatINR(s.suggested_fd_sweep_inr) }))}</p>
             <a class="btn btn-primary btn-sm" href="/?sweep=${Math.round(s.suggested_fd_sweep_inr)}">${esc(t("eq_lock_btn"))}</a></section>`
        : "";
      eqInsights.innerHTML = `
        ${flags.length ? `<section class="rail-block"><h3 class="rail-h">${esc(t("eq_watch_h"))}</h3><ul class="rail-list">${flags.map((f) => `<li>${esc(svText(f))}</li>`).join("")}</ul></section>` : ""}
        ${sweep}
        ${recs.length ? `<details class="rail-block rail-fold"><summary class="rail-h">${esc(t("eq_notes_h"))} (${recs.length})</summary><ul class="rail-list">${recs.map((r) => `<li>${esc(svText(r))}</li>`).join("")}</ul></details>` : ""}`;

      // Holdings: one calm row each; details open on demand (same pattern as My Deposits).
      eqList.innerHTML = (analysis.holdings || [])
        .slice()
        .sort((x, y) => (y.weight_pct || 0) - (x.weight_pct || 0))
        .map((h) => {
          const gain = h.pnl_inr >= 0;
          return `<details class="dep-row eq-row ${gain ? "is-up" : "is-down"}">
            <summary>
              <span class="dep-who"><strong>${esc(h.symbol)}</strong><small>${esc(h.company_name)}</small></span>
              <span class="eq-weight"><span class="wbar"><i data-w="${Math.min(100, Number(h.weight_pct) || 0)}"></i></span><b>${h.weight_pct}%</b></span>
              <span class="dep-val tabular-nums">${formatINR(h.current_inr)}</span>
              <span class="eq-chip ${gain ? "pnl-pos" : "pnl-neg"}">${pct(h.pnl_pct)}</span>
            </summary>
            <div class="dep-body">
              <dl class="eq-facts">
                <div><dt>${esc(t("eq_invested"))}</dt><dd>${formatINR(h.invested_inr)}</dd></div>
                <div><dt>${esc(t("eq_pnl"))}</dt><dd class="${gain ? "pnl-pos" : "pnl-neg"}">${signed(h.pnl_inr)}</dd></div>
                <div><dt>${esc(t("eq_sector"))}</dt><dd>${esc(svSector(h.sector))}</dd></div>
                <div><dt>${esc(t("eq_tax"))}</dt><dd>${esc(svText(h.tax_bucket))}</dd></div>
              </dl>
              <p><span class="pill">${esc(svText(h.educational_cue))}</span></p>
              <p class="muted">${esc(svText(h.scenario_note))}</p>
            </div>
          </details>`;
        })
        .join("");
      eqList.querySelectorAll("[data-w]").forEach((el) => { el.style.width = `${el.dataset.w}%`; });
    }
    window.addEventListener("vs:lang-changed", () => { if (lastEquity) renderEquityAnalysis(lastEquity); });

    async function runEquityGoalCopilot() {
      if (!eqCopilotBox) return;
      const goal = (eqGoalInput && eqGoalInput.value.trim()) || "Monitor my equity portfolio for concentration, earnings risks, STCG/LTCG tax, and FD profit-sweep ideas.";
      eqCopilotBox.classList.remove("hidden");
      eqCopilotBox.innerHTML = `<span class="loading-inline"><span class="spinner" aria-hidden="true"></span> ${esc(t("eq_analyzing"))}</span>`;
      try {
        const res = await apiFetch("/api/copilot/ask", {
          method: "POST",
          body: JSON.stringify({
            prompt: goal,
            tax_slab_pct: 20,
            include_live_search: Boolean(eqLiveSearch && eqLiveSearch.checked),
          }),
        });
        renderCopilotResult(eqCopilotBox, res.copilot);
      } catch (err) {
        eqCopilotBox.innerHTML = `<span class="field-error">${esc(err.message || "Unable to run copilot analysis.")}</span>`;
      }
    }

    if (eqForm) {
      eqForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (eqErr) eqErr.classList.add("hidden");
        const submitBtn = document.getElementById("btn-equity-analyze");
        const file = eqFileInput && eqFileInput.files && eqFileInput.files[0];
        if (!file) {
          await withButtonBusy(submitBtn, t("busy_analyzing"), () => runEquityGoalCopilot());
          return;
        }
        if (file.size > 512 * 1024) {
          if (eqErr) {
            eqErr.textContent = t("eq_err_size");
            eqErr.classList.remove("hidden");
          }
          return;
        }
        await withButtonBusy(submitBtn, t("busy_analyzing"), async () => {
          try {
            const b64 = await new Promise((resolve, reject) => {
              const reader = new FileReader();
              reader.onload = () => resolve(String(reader.result || ""));
              reader.onerror = () => reject(new Error("Could not read spreadsheet file."));
              reader.readAsDataURL(file);
            });
            const res = await apiFetch("/api/equity/upload", {
              method: "POST",
              body: JSON.stringify({
                filename: file.name,
                content_b64: b64,
                goal: (eqGoalInput && eqGoalInput.value) || "",
                tax_slab_pct: 20,
              }),
            });
            renderEquityAnalysis(res.analysis);
            if (eqDialog && eqDialog.open) eqDialog.close();
            await runEquityGoalCopilot();
          } catch (err) {
            if (eqErr) {
              eqErr.textContent = err.message || "Unable to parse holdings spreadsheet.";
              eqErr.classList.remove("hidden");
            }
          }
        });
      });
    }

    const btnSampleEq = document.getElementById("btn-load-sample-equity");
    if (btnSampleEq) {
      btnSampleEq.addEventListener("click", async () => {
        if (eqErr) eqErr.classList.add("hidden");
        await withButtonBusy(btnSampleEq, t("busy_loading"), async () => {
          const res = await apiFetch("/api/equity/sample", { method: "POST", body: "{}" });
          renderEquityAnalysis(res.analysis);
          await runEquityGoalCopilot();
        });
      });
    }

    const btnAskEqOnly = document.getElementById("btn-equity-ask-only");
    if (btnAskEqOnly) {
      btnAskEqOnly.addEventListener("click", () => withButtonBusy(btnAskEqOnly, t("busy_running"), runEquityGoalCopilot));
    }

    const btnClearEq = document.getElementById("btn-clear-equity");
    if (btnClearEq) {
      btnClearEq.addEventListener("click", async () => {
        await withButtonBusy(btnClearEq, t("busy_clearing"), async () => {
          const res = await apiFetch("/api/equity/clear", { method: "POST", body: "{}" });
          renderEquityAnalysis(res.analysis);
        });
      });
    }


    apiFetch("/api/equity", { method: "GET" })
      .then((r) => {
        renderEquityAnalysis(r.analysis);
        if (r.analysis && (r.analysis.abnormal_alerts || []).length) {
          showToast(`🚨 ${r.analysis.abnormal_alerts.length} equity anomaly alert(s) detected`);
        }
      })
      .catch(() => {});

    setInterval(() => {
      if (!eqAutoMonitor || !eqAutoMonitor.checked) return;
      if (document.hidden) return;
      apiFetch("/api/equity", { method: "GET" })
        .then((r) => {
          if (r.analysis && r.analysis.summary && r.analysis.summary.holdings_count > 0) {
            renderEquityAnalysis(r.analysis);
          }
        })
        .catch(() => {});
    }, 60000);
    return;
  }

  // ======================== ACCOUNT / ROLE PAGE LOGIC ========================
  const accountCard = document.getElementById("account-status-card");
  if (accountCard) {
    const adminPanel = document.getElementById("admin-users-panel");
    const adminTbody = document.querySelector("#admin-users-table tbody");
    const adminSummary = document.getElementById("admin-guest-summary");
    const adminInviteHint = document.getElementById("admin-invite-hint");
    const adminStatus = document.getElementById("admin-action-status");
    const superPanel = document.getElementById("superadmin-dashboard-panel");
    const superDashSub = document.getElementById("superadmin-dash-sub");
    const superKpiGrid = document.getElementById("superadmin-kpi-grid");
    const superActivityTbody = document.querySelector("#superadmin-activity-table tbody");
    const superRecentTbody = document.querySelector("#superadmin-recent-table tbody");
    const notifyPanel = document.getElementById("notify-settings-panel");
    const notifyForm = document.getElementById("notify-settings-form");
    const notifyStatus = document.getElementById("notify-save-status");
    const notifyOutboxTbody = document.querySelector("#notify-outbox-table tbody");
    const notifyOutboxPager = document.getElementById("notify-outbox-pager");
    const superUsersPager = document.getElementById("superadmin-users-pager");
    const superRecentPager = document.getElementById("superadmin-recent-pager");
    const adminUsersPager = document.getElementById("admin-users-pager");
    const regRoleSel = document.getElementById("reg_role");
    const adminCodeBox = document.getElementById("reg_admin_code_box");
    const bootstrapHint = document.getElementById("reg_bootstrap_hint");
    let hasAdmin = false;
    let hasSuperAdmin = false;
    let activeActorRole = null;
    let currOutboxPage = 1;
    let currSuperUsersPage = 1;
    let currSuperRecentPage = 1;
    let currAdminPage = 1;

    function renderNotificationOutbox(items, pagination) {
      if (!notifyOutboxTbody) return;
      notifyOutboxTbody.innerHTML = (items && items.length)
        ? items
            .map((n) => {
              const waDigits = String(n.recipient || "").replace(/\D/g, "");
              const quickLink =
                n.channel === "WHATSAPP" && waDigits
                  ? `<div><a href="https://wa.me/${esc(waDigits)}?text=${encodeURIComponent(n.message_body)}" target="_blank" rel="noopener noreferrer">Open WhatsApp</a></div>`
                  : n.channel === "EMAIL" && n.recipient
                  ? `<div><a href="mailto:${esc(n.recipient)}?subject=${encodeURIComponent(n.subject)}&body=${encodeURIComponent(n.message_body)}">Open Email</a></div>`
                  : "";
              return `<tr>
                <td><span class="pill">${esc(n.channel)}</span></td>
                <td>${esc(n.recipient)}</td>
                <td>${esc(n.event_type)}</td>
                <td><strong>${esc(n.subject)}</strong><div class="muted">${esc(n.message_body)}</div>${quickLink}</td>
                <td><span class="${n.delivery_status === "FAILED" ? "badge-urgent" : "badge-active"}">${esc(n.delivery_status)}</span><div class="muted">${esc(n.provider_note)}</div></td>
                <td>${esc(n.created_at)}</td>
              </tr>`;
            })
            .join("")
        : '<tr><td colspan="6" class="muted">No Email / WhatsApp / SMS alerts dispatched yet. Configure your contact above and click Send Test Alert or add an upcoming deposit.</td></tr>';
      renderPager(notifyOutboxPager, pagination, (p) => loadNotificationOutbox(p));
    }

    async function loadNotificationOutbox(page = 1) {
      currOutboxPage = page;
      const res = await apiFetch(`/api/notifications?page=${page}&page_size=8`, { method: "GET" });
      renderNotificationOutbox(res.notifications || [], res.pagination);
    }

    async function loadSuperAdminDashboard(uPage = currSuperUsersPage, rPage = currSuperRecentPage) {
      if (!superPanel) return;
      currSuperUsersPage = uPage;
      currSuperRecentPage = rPage;
      try {
        const dash = await apiFetch(
          `/api/superadmin/dashboard?user_page=${uPage}&recent_page=${rPage}&page_size=8`,
          { method: "GET" }
        );
        const s = dash.summary;
        superPanel.classList.remove("hidden");
        if (superDashSub) {
          superDashSub.textContent = `Roles: USER (${s.role_counts.USER || 0}) · ADMIN (${s.role_counts.ADMIN || 0}) · SUPERADMIN (${s.role_counts.SUPERADMIN || 0})`;
        }
        if (superKpiGrid) {
          superKpiGrid.innerHTML = `
            <div class="kpi"><span class="kpi-label">Registered Users</span><span class="kpi-value">${s.total_users}</span><span class="kpi-sub">Active ${s.active_users} · Dormant ${s.dormant_users} · Guests ${s.guest_sessions_total}</span></div>
            <div class="kpi"><span class="kpi-label">Tracked Deposits</span><span class="kpi-value">${formatINR(s.total_portfolio_inr)}</span><span class="kpi-sub">${s.total_deposits} FD/RD account(s)</span></div>
            <div class="kpi"><span class="kpi-label">AI Plans Run</span><span class="kpi-value">${s.total_plans}</span><span class="kpi-sub">Lump-Sum ${s.lump_sum_plans} · Step-Up ${s.monthly_goal_plans}</span></div>
            <div class="kpi"><span class="kpi-label">Alerts &amp; Feedback</span><span class="kpi-value">${s.total_alerts} Alerts</span><span class="kpi-sub">${s.triggered_alerts} triggered · ${s.total_feedback} feedback (${s.helpful_feedback} helpful)</span></div>
          `;
        }
        if (superActivityTbody) {
          superActivityTbody.innerHTML = dash.per_user_activity.length
            ? dash.per_user_activity
                .map(
                  (u) => `<tr>
                    <td><strong>@${esc(u.username)}</strong><div class="muted">${esc(u.display_name)}</div></td>
                    <td><span class="pill">${esc(u.role)}</span></td>
                    <td><span class="${u.is_dormant ? "badge-notice" : "badge-active"}">${u.is_dormant ? "Dormant" : "Active"}</span></td>
                    <td>${u.deposit_count}</td>
                    <td>${u.plans_count}</td>
                    <td>${u.alerts_count}</td>
                    <td>${u.feedback_count}</td>
                    <td>${esc(u.last_plan_at || u.last_seen_at || u.created_at || "-")}</td>
                    <td>${u.role === "SUPERADMIN" ? "" : u.status === "SUSPENDED"
                      ? `<button type="button" class="btn btn-secondary btn-sm" data-suspend="0" data-uid="${Number(u.id)}">${esc(t("acc4_ap_reinstate"))}</button>`
                      : u.status === "ACTIVE"
                        ? `<button type="button" class="btn btn-secondary btn-sm" data-suspend="1" data-uid="${Number(u.id)}">${esc(t("acc4_ap_suspend"))}</button>`
                        : `<span class="muted">${esc(u.status || "")}</span>`}</td>
                  </tr>`
                )
                .join("")
            : '<tr><td colspan="9" class="muted">No registered user activity yet.</td></tr>';
          renderPager(superUsersPager, dash.user_pagination, (p) => loadSuperAdminDashboard(p, currSuperRecentPage));
        }
        renderPendingInvites(dash.pending_invites || []);
        renderPendingUsers(dash.pending_users || [], dash.approval_required);
        const auditBody = document.querySelector("#superadmin-audit-table tbody");
        if (auditBody) {
          const rows = dash.audit_log || [];
          auditBody.innerHTML = rows.length
            ? rows
                .map(
                  (a) => `<tr><td>${esc(a.created_at)}</td><td><strong>@${esc(a.actor_username)}</strong> (${esc(a.actor_role)})</td><td>${esc(a.action)}</td><td>${esc(a.target)}${a.detail ? " · " + esc(a.detail) : ""}</td></tr>`
                )
                .join("")
            : `<tr><td colspan="4" class="muted">${esc(t("acc2_audit_empty"))}</td></tr>`;
        }
        if (superRecentTbody) {
          superRecentTbody.innerHTML = dash.recent_activities.length
            ? dash.recent_activities
                .map(
                  (a) => `<tr>
                    <td>${esc(a.timestamp)}</td>
                    <td><strong>${esc(a.actor)}</strong></td>
                    <td>${esc(a.action)}</td>
                    <td>${esc(a.detail)}</td>
                  </tr>`
                )
                .join("")
            : '<tr><td colspan="4" class="muted">No recent platform activity recorded yet.</td></tr>';
          renderPager(superRecentPager, dash.recent_pagination, (p) => loadSuperAdminDashboard(currSuperUsersPage, p));
        }
      } catch (_) {
        superPanel.classList.add("hidden");
      }
    }

    const btnRefreshSuper = document.getElementById("btn-refresh-superadmin");
    if (btnRefreshSuper) {
      btnRefreshSuper.addEventListener("click", () => loadSuperAdminDashboard(1, 1));
    }

    // ---- Email verification + admin invites (account page) ----
    let evUser = null;
    function evMsg(id, key, vars) {
      const el = document.getElementById(id);
      if (el) el.textContent = key ? (vars ? tpl(key, vars) : t(key)) : "";
    }
    function syncEmailVerifyUI(u) {
      evUser = u || null;
      const box = document.getElementById("email-verify-box");
      const inv = document.getElementById("invite-redeem-box");
      if (!box || !inv) return;
      if (!u) {
        box.classList.add("hidden");
        inv.classList.add("hidden");
        return;
      }
      const verified = Boolean(u.email_verified);
      const hasEmail = Boolean(u.email);
      box.classList.remove("hidden");
      const st = document.getElementById("ev-state");
      st.textContent = t(verified ? "acc3_ev_yes" : "acc3_ev_no");
      document.getElementById("ev-need").classList.toggle("hidden", hasEmail || verified);
      document.getElementById("ev-controls").classList.toggle("hidden", verified);
      inv.classList.toggle("hidden", u.role !== "USER");
    }
    function evErrorKey(err) {
      const map = { invalid: "acc3_ev_invalid", expired: "acc3_ev_expired", locked: "acc3_ev_locked", email_unavailable: "acc3_ev_unavail" };
      if (err && err.status === 429 && !err.code) return "acc3_ev_wait";
      return map[err && err.code] || "acc3_ev_wait";
    }
    function bindEmailInvite() {
      const send = document.getElementById("ev-send");
      const check = document.getElementById("ev-check");
      const redeem = document.getElementById("inv-redeem");
      const siSend = document.getElementById("si-send");
      const siTbody = document.querySelector("#si-pending-table tbody");
      if (send) {
        send.addEventListener("click", async () => {
          evMsg("ev-msg", "");
          await withButtonBusy(send, t("busy_saving"), async () => {
            try {
              const typed = ((document.getElementById("prof_email") || {}).value || "").trim();
              const saved = String((evUser && evUser.email) || "").trim();
              if (!typed && !saved) {
                evMsg("ev-msg", "acc3_ev_need");
                return;
              }
              if (typed && typed.toLowerCase() !== saved.toLowerCase()) {
                // save the typed address first so the code goes to what the user sees
                try {
                  const r = await apiFetch("/api/account/notifications", {
                    method: "POST",
                    body: JSON.stringify({
                      email: typed,
                      phone: (document.getElementById("prof_phone") || {}).value || "",
                      notify_channel: (document.getElementById("prof_notify_channel") || {}).value || "IN_APP",
                    }),
                  });
                  evUser = r.user || evUser;
                } catch (saveErr) {
                  evMsg("ev-msg", saveErr && saveErr.status === 401 ? "acc3_ev_signin" : "acc3_si_bad_email");
                  return;
                }
              }
              await apiFetch("/api/account/email/send-code", { method: "POST", body: "{}" });
              evMsg("ev-msg", "acc3_ev_sent");
            } catch (err) {
              evMsg("ev-msg", err && err.status === 401 ? "acc3_ev_signin" : evErrorKey(err));
            }
          });
        });
      }
      if (check) {
        check.addEventListener("click", async () => {
          const code = (document.getElementById("ev-code").value || "").trim();
          await withButtonBusy(check, t("busy_saving"), async () => {
            try {
              await apiFetch("/api/account/email/verify", { method: "POST", body: JSON.stringify({ code }) });
              evMsg("ev-msg", "acc3_ev_done");
              document.getElementById("ev-code").value = "";
              await refreshAccountStatus(true);
            } catch (err) {
              evMsg("ev-msg", err && err.code ? evErrorKey(err) : "acc3_ev_invalid");
            }
          });
        });
      }
      if (redeem) {
        redeem.addEventListener("click", async () => {
          const token = (document.getElementById("inv-token").value || "").trim();
          await withButtonBusy(redeem, t("busy_saving"), async () => {
            try {
              await apiFetch("/api/account/redeem-invite", { method: "POST", body: JSON.stringify({ token }) });
              document.getElementById("inv-token").value = "";
              evMsg("inv-msg", "acc3_inv_ok");
              await refreshAccountStatus(true);
            } catch (err) {
              evMsg("inv-msg", err && err.code === "unverified" ? "acc3_inv_unver" : "acc3_inv_bad");
            }
          });
        });
      }
      if (siSend) {
        siSend.addEventListener("click", async () => {
          const email = (document.getElementById("si-email").value || "").trim();
          await withButtonBusy(siSend, t("busy_saving"), async () => {
            try {
              await apiFetch("/api/superadmin/invites", { method: "POST", body: JSON.stringify({ email }) });
              evMsg("si-msg", "acc3_si_sent", { email });
              document.getElementById("si-email").value = "";
              await loadSuperAdminDashboard();
            } catch (err) {
              evMsg("si-msg", err && err.code === "email_unavailable" ? "acc3_ev_unavail" : "acc3_si_bad_email");
            }
          });
        });
      }
      if (siTbody) {
        siTbody.addEventListener("click", async (ev) => {
          const btn = ev.target.closest("button[data-revoke]");
          if (!btn) return;
          try {
            await apiFetch("/api/superadmin/invites/revoke", { method: "POST", body: JSON.stringify({ id: Number(btn.dataset.revoke) }) });
            await loadSuperAdminDashboard();
          } catch (err) {
            /* already used or revoked: the refresh below shows the real state */
            await loadSuperAdminDashboard();
          }
        });
      }
    }
    function renderPendingInvites(list) {
      const tb = document.querySelector("#si-pending-table tbody");
      if (!tb) return;
      tb.innerHTML = list && list.length
        ? list
            .map(
              (i) => `<tr><td>${esc(i.email)}</td><td>${esc(i.expires_at)}</td><td><button type="button" class="btn btn-secondary btn-sm" data-revoke="${Number(i.id)}">${esc(t("acc3_si_revoke"))}</button></td></tr>`
            )
            .join("")
        : `<tr><td colspan="3" class="muted">${esc(t("acc3_si_none"))}</td></tr>`;
    }
    bindEmailInvite();

    function syncAdminRegistrationUI() {
      if (!regRoleSel) return;
      const superOpt = regRoleSel.querySelector('option[value="SUPERADMIN"]');
      if (superOpt) {
        superOpt.disabled = hasSuperAdmin;
        superOpt.textContent = hasSuperAdmin
          ? "Super Admin (SUPERADMIN — Already Active; Sign In Left)"
          : "Super Admin (SUPERADMIN — First-User Owner Setup)";
        if (hasSuperAdmin && regRoleSel.value === "SUPERADMIN") {
          regRoleSel.value = "USER";
        }
      }
      const roleVal = regRoleSel.value;
      const needInvite = (roleVal === "ADMIN" || (roleVal === "SUPERADMIN" && !hasSuperAdmin)) && hasAdmin;
      if (adminCodeBox) {
        adminCodeBox.classList.toggle("hidden", !needInvite);
      }
      if (bootstrapHint) {
        if (!hasAdmin && isAdminRole(roleVal)) {
          bootstrapHint.textContent =
            "First-User Bootstrap Active: No invite code required because no Admin/SuperAdmin exists yet.";
          bootstrapHint.classList.remove("hidden");
        } else if (needInvite) {
          bootstrapHint.textContent =
            "An Admin already exists. Enter the Admin Invite Code or ask an existing Admin/SuperAdmin to promote your account.";
          bootstrapHint.classList.remove("hidden");
        } else {
          bootstrapHint.classList.add("hidden");
        }
      }
    }

    function renderAdminUsers(data, currentUserId) {
      if (!adminPanel || !adminTbody) return;
      if (adminSummary) {
        adminSummary.textContent = `Registered users: ${data.total_users != null ? data.total_users : data.users.length} • Guest sessions: ${data.guest_sessions_total} (${data.dormant_guest_sessions} dormant)`;
      }
      if (adminInviteHint) {
        if (data.admin_invite_code) {
          adminInviteHint.innerHTML = `Secondary Admin Invite Code: <code>${esc(data.admin_invite_code)}</code> (share with co-admins or promote any user below).`;
          adminInviteHint.classList.remove("hidden");
        } else {
          adminInviteHint.classList.add("hidden");
        }
      }
      adminTbody.innerHTML = data.users
        .map((u) => {
          const isSelf = Number(u.id) === Number(currentUserId);
          const isSuperActor = activeActorRole === "SUPERADMIN";
          const lockedSuper = u.role === "SUPERADMIN" && !isSuperActor;
          const adminCannotDelete = !isSuperActor && !["USER", "SENIOR"].includes(u.role); // ADMIN manages ordinary accounts only
          const disableActions = isSelf || lockedSuper;
          const disableRole = disableActions || !isSuperActor; // only a SuperAdmin changes roles
          const disableDelete = disableActions || adminCannotDelete;
          const canAssignSuper = activeActorRole === "SUPERADMIN" || u.role === "SUPERADMIN";
          return `<tr>
            <td><strong>@${esc(u.username)}</strong>${isSelf ? ' <span class="pill">You</span>' : ""}</td>
            <td>${esc(u.display_name)}</td>
            <td>
              <select class="admin-role-select" data-uid="${u.id}" aria-label="${esc(t("acc2_th_role"))}" ${disableRole ? "disabled" : ""}>
                <option value="USER" ${u.role === "USER" ? "selected" : ""}>USER</option>
                <option value="ADMIN" ${u.role === "ADMIN" ? "selected" : ""}>ADMIN</option>
                ${canAssignSuper ? `<option value="SUPERADMIN" ${u.role === "SUPERADMIN" ? "selected" : ""}>SUPERADMIN</option>` : ""}
              </select>
            </td>
            <td>${u.deposit_count}</td>
            <td><span class="${u.is_dormant ? "badge-notice" : "badge-active"}">${u.is_dormant ? "Dormant" : "Active"}</span></td>
            <td>
              <button type="button" class="btn btn-secondary btn-sm admin-del-btn" data-uid="${u.id}" ${disableDelete ? "disabled" : ""}>${esc(t("acc2_delete"))}</button>
            </td>
          </tr>`;
        })
        .join("");

      adminTbody.querySelectorAll(".admin-role-select").forEach((sel) => {
        sel.addEventListener("change", async () => {
          adminStatus.classList.add("hidden");
          try {
            const res = await apiFetch("/api/admin/users/role", {
              method: "POST",
              body: JSON.stringify({ user_id: Number(sel.dataset.uid), role: sel.value }),
            });
            adminStatus.textContent = "Updated user role.";
            adminStatus.classList.remove("hidden");
            renderAdminUsers(res.summary, currentUserId);
            if (activeActorRole === "SUPERADMIN") loadSuperAdminDashboard().catch(() => {});
          } catch (err) {
            adminStatus.textContent = err.message;
            adminStatus.classList.remove("hidden");
          }
        });
      });

      adminTbody.querySelectorAll(".admin-del-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          adminStatus.classList.add("hidden");
          try {
            const res = await apiFetch("/api/admin/users/delete", {
              method: "POST",
              body: JSON.stringify({ user_id: Number(btn.dataset.uid) }),
            });
            adminStatus.textContent = "Deleted user account and associated data.";
            adminStatus.classList.remove("hidden");
            renderAdminUsers(res.summary, currentUserId);
            if (activeActorRole === "SUPERADMIN") loadSuperAdminDashboard().catch(() => {});
          } catch (err) {
            adminStatus.textContent = err.message;
            adminStatus.classList.remove("hidden");
            if (/session has ended/i.test(err.message)) refreshAccountStatus(true).catch(() => {});
          }
        });
      });
      renderPager(adminUsersPager, data.pagination, (p) => loadAdminUsers(currentUserId, p));
    }

    async function loadAdminUsers(currentUserId, page = currAdminPage) {
      if (!adminPanel) return;
      currAdminPage = page;
      try {
        const data = await apiFetch(`/api/admin/users?page=${page}&page_size=10`, { method: "GET" });
        adminPanel.classList.remove("hidden");
        renderAdminUsers(data, currentUserId);
      } catch (_) {
        adminPanel.classList.add("hidden");
      }
    }

    const btnPurge = document.getElementById("btn-purge-dormant");
    if (btnPurge) {
      btnPurge.addEventListener("click", async () => {
        await withButtonBusy(btnPurge, t("busy_purging"), async () => {
          const res = await apiFetch("/api/admin/users/purge-dormant", { method: "POST", body: "{}" });
          if (adminStatus) {
            adminStatus.textContent = `Purged ${res.purged.purged_guest_sessions} dormant guest session(s).`;
            adminStatus.classList.remove("hidden");
          }
          const sess = lastSessionSnapshot || await getSessionSnapshot();
          if (sess && sess.current_user) {
            renderAdminUsers(res.summary, sess.current_user.id);
            if (sess.current_user.role === "SUPERADMIN") loadSuperAdminDashboard().catch(() => {});
          }
        });
      });
    }

    async function refreshAccountStatus(forceRefresh = false) {
      const sess = await getSessionSnapshot(forceRefresh);
      hasAdmin = Boolean(sess.has_admin);
      hasSuperAdmin = Boolean(sess.has_superadmin);
      activeActorRole = sess.current_user ? sess.current_user.role : null;
      syncAdminRegistrationUI();
      if (sess.current_user) {
        const u = sess.current_user;
        accountCard.innerHTML = `
          <div class="label-with-hint">
            <div>
              <strong>${esc(tpl("acc2_signed_in_as", { name: u.display_name, user: "@" + u.username }))}</strong>
              <span class="pill">${esc(u.role)}</span>
              <div class="muted">${esc(tpl("acc2_stats", { d: sess.portfolio_summary.total_deposits, p: (sess.history || []).length, a: (sess.alerts || []).length }))}</div>
            </div>
            <button id="btn-logout" type="button" class="btn btn-secondary btn-sm">${esc(t("acc2_signout"))}</button>
          </div>
        `;
        document.getElementById("btn-logout").addEventListener("click", async () => {
          const lo = await apiFetch("/api/auth/logout", { method: "POST", body: "{}" });
          updateCsrfToken(lo.csrf_token);
          sessionStorage.removeItem("vs_byok_gemini_key");
          ["byok-gemini-key", "login_username", "login_password", "login_totp_code", "mfa-verify-code", "mfa-disable-code"].forEach((id) => {
            const el = document.getElementById(id);
            if (el) el.value = "";
          });
          await refreshAccountStatus(true);
        });
        if (notifyPanel) {
          notifyPanel.classList.remove("hidden");
          const pEmail = document.getElementById("prof_email");
          const pPhone = document.getElementById("prof_phone");
          const pChan = document.getElementById("prof_notify_channel");
          if (pEmail) pEmail.value = u.email || "";
          if (pPhone) pPhone.value = u.phone || "";
          if (pChan) pChan.value = u.notify_channel || "IN_APP";
          renderNotificationOutbox(sess.notifications || [], sess.notifications_pagination);
        }
        syncEmailVerifyUI(u);
        const parallelLoads = [];
        if (u.role === "SUPERADMIN") {
          parallelLoads.push(loadSuperAdminDashboard());
        } else if (superPanel) {
          superPanel.classList.add("hidden");
        }
        if (isAdminRole(u.role)) {
          parallelLoads.push(loadAdminUsers(u.id));
        } else if (adminPanel) {
          adminPanel.classList.add("hidden");
        }
        if (parallelLoads.length) await Promise.all(parallelLoads);
      } else {
        if (notifyPanel) notifyPanel.classList.add("hidden");
        syncEmailVerifyUI(null);
        if (superPanel) superPanel.classList.add("hidden");
        accountCard.innerHTML = `<strong>${esc(t("acc2_guest_h"))}</strong><div class="muted">${esc(t("acc2_guest_sub"))}</div>`;
        if (adminPanel) adminPanel.classList.add("hidden");
      }
      syncGoogleAuthUI(sess);
      syncEraseForm(sess);
    }

    // Accounts created with Google have no password: they confirm erasure by typing their account email.
    function syncEraseForm(sess) {
      const el = document.getElementById("self-delete-password");
      if (!el) return;
      const sso = Boolean(sess.google_enabled);
      el.dataset.mode = sso ? "email" : "password";
      el.type = sso ? "email" : "password";
      el.autocomplete = "off";
      const key = sso ? "acc4_w_erase_ph" : "acc2_ph_pw_confirm";
      el.setAttribute("data-i18n-placeholder", key);
      el.placeholder = t(key);
    }

    // ---- Google sign-in, consent, waiting screens ----
    let pendingPoll = null;
    let pendingCount = 0;
    function syncGoogleAuthUI(sess) {
      const google = Boolean(sess.google_enabled);
      const pu = sess.current_user ? null : sess.pending_user;
      const show = (id, on) => document.getElementById(id)?.classList.toggle("hidden", !on);
      document.getElementById("acc-auth")?.classList.toggle("acc-auth--google", google);
      show("acc-card-google", google && !pu);
      show("acc-card-consent", Boolean(pu && pu.status === "PENDING_CONSENT"));
      show("acc-card-waiting", Boolean(pu && pu.status !== "PENDING_CONSENT"));
      show("acc-erase-pending", Boolean(pu));
      // While waiting for the owner's decision, check quietly so approval takes effect without a manual refresh.
      const waiting = Boolean(pu && pu.status === "PENDING_APPROVAL");
      if (waiting && !pendingPoll) {
        pendingPoll = setInterval(() => { if (!document.hidden) refreshAccountStatus(true).catch(() => {}); }, 8000);
      } else if (!waiting && pendingPoll) {
        clearInterval(pendingPoll);
        pendingPoll = null;
      }
      if (!pu) return;
      if (pu.status === "PENDING_CONSENT") {
        document.getElementById("consent-email").textContent = tpl("acc4_c_as", { email: pu.email || "" });
        const nm = document.getElementById("cn_name");
        if (nm && !nm.value) nm.value = pu.display_name || "";
        const lg = document.getElementById("cn_lang");
        if (lg && !lg.dataset.touched) lg.value = i18n.getLang();
      } else {
        const key = { PENDING_APPROVAL: "pending", DECLINED: "declined", SUSPENDED: "suspended" }[pu.status] || "declined";
        document.getElementById("waiting-h").textContent = t("acc4_w_" + key + "_h");
        document.getElementById("waiting-sub").textContent = t("acc4_w_" + key + "_sub");
      }
    }

    (function showSigninError() {
      let code = "";
      try {
        const q = new URLSearchParams(window.location.search);
        code = q.get("signin_error") || "";
        if (code) {
          q.delete("signin_error");
          const rest = q.toString();
          window.history.replaceState(null, "", window.location.pathname + (rest ? "?" + rest : ""));
        }
      } catch (_) { return; }
      if (!/^[a-z_]{1,40}$/.test(code)) return;
      const k = "acc4_e_" + code;
      const msg = t(k) === k ? t("acc4_e_generic") : t(k);
      const box = document.getElementById("signin-error");
      if (box) { box.textContent = msg; box.classList.remove("hidden"); }
      showToast(msg);
    })();

    document.getElementById("cn_lang")?.addEventListener("change", (e) => { e.target.dataset.touched = "1"; });
    const consentForm = document.getElementById("consent-form");
    consentForm?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("consent-form-error");
      errBox.classList.add("hidden");
      consentForm.querySelectorAll(".field-error").forEach((el) => (el.textContent = ""));
      if (!document.getElementById("cn_consent").checked) {
        consentForm.querySelector('[data-err="consent"]').textContent = t("acc4_c_need_consent");
        return;
      }
      const slab = document.getElementById("cn_slab").value;
      const lang = document.getElementById("cn_lang").value;
      await withButtonBusy(consentForm.querySelector('button[type="submit"]'), t("busy_signing_in"), async () => {
        try {
          await apiFetch("/api/account/consent", {
            method: "POST",
            body: JSON.stringify({
              consent: true,
              display_name: document.getElementById("cn_name").value,
              language: lang,
              tax_slab: slab === "" ? null : Number(slab),
              is_senior: document.getElementById("cn_senior").checked,
              phone: document.getElementById("cn_phone").value,
            }),
          });
          i18n.setLang(lang);
          await refreshAccountStatus(true);
        } catch (err) {
          if (err.status === 503) { errBox.textContent = t("acc4_w_full_sub"); errBox.classList.remove("hidden"); }
          else renderAuthValidationErrors(consentForm, errBox, err, t("acc4_e_generic"));
        }
      });
    });

    document.getElementById("btn-waiting-signout")?.addEventListener("click", async () => {
      const lo = await apiFetch("/api/auth/logout", { method: "POST", body: "{}" });
      updateCsrfToken(lo.csrf_token);
      await refreshAccountStatus(true);
    });

    document.getElementById("btn-erase-pending")?.addEventListener("click", async () => {
      const msg = document.getElementById("erase-pending-msg");
      msg.textContent = "";
      try {
        const r = await apiFetch("/api/account/delete", {
          method: "POST",
          body: JSON.stringify({ confirm_email: document.getElementById("erase-confirm-email").value }),
        });
        updateCsrfToken(r.csrf_token);
        document.getElementById("erase-confirm-email").value = "";
        await refreshAccountStatus(true);
      } catch (err) {
        msg.textContent = err.status === 401 ? t("acc4_w_erase_bad") : t("acc4_ap_fail");
      }
    });

    // ---- SuperAdmin: approvals, suspend, approval switch ----
    function renderPendingUsers(list, required) {
      const sw = document.getElementById("approval-switch");
      if (sw) sw.checked = Boolean(required);
      const count = list ? list.length : 0;
      if (count !== pendingCount) { pendingCount = count; syncAccTabs(); }
      const note = document.getElementById("approval-msg");
      if (note) note.textContent = required ? t("acc4_ap_on") : t("acc4_ap_off");
      const tb = document.querySelector("#pending-users-table tbody");
      if (!tb) return;
      tb.innerHTML = list && list.length
        ? list.map((u) => `<tr><td>${esc(u.display_name)}</td><td>${esc(u.email)}</td><td>${esc(u.created_at)}</td><td>
            <button type="button" class="btn btn-primary btn-sm" data-decide="1" data-uid="${Number(u.id)}">${esc(t("acc4_ap_approve"))}</button>
            <button type="button" class="btn btn-secondary btn-sm" data-decide="0" data-uid="${Number(u.id)}">${esc(t("acc4_ap_decline"))}</button></td></tr>`).join("")
        : `<tr><td colspan="4" class="muted">${esc(t("acc4_ap_none"))}</td></tr>`;
    }
    async function superAction(url, body) {
      const note = document.getElementById("approval-msg");
      try {
        await apiFetch(url, { method: "POST", body: JSON.stringify(body) });
        await loadSuperAdminDashboard();
        if (note) note.textContent = t("acc4_ap_done");
      } catch (_) {
        if (note) note.textContent = t("acc4_ap_fail");
        await loadSuperAdminDashboard();
      }
    }
    document.getElementById("pending-users-table")?.addEventListener("click", (e) => {
      const b = e.target.closest("button[data-decide]");
      if (b) superAction("/api/superadmin/users/decision", { user_id: Number(b.dataset.uid), approve: b.dataset.decide === "1" });
    });
    document.getElementById("superadmin-activity-table")?.addEventListener("click", (e) => {
      const b = e.target.closest("button[data-suspend]");
      if (b) superAction("/api/superadmin/users/suspend", { user_id: Number(b.dataset.uid), suspended: b.dataset.suspend === "1" });
    });
    document.getElementById("approval-switch")?.addEventListener("change", (e) => {
      superAction("/api/superadmin/settings/approval", { required: e.target.checked });
    });

    if (regRoleSel) {
      regRoleSel.addEventListener("change", syncAdminRegistrationUI);
    }

    // ---- Tabs and sign-in / create-account switch (layout only; panels keep their own logic) ----
    const accTabs = document.getElementById("acc-tabs");
    const TAB_ORDER = ["alerts", "security", "privacy", "admin"];
    let activeTab = "";
    try { activeTab = sessionStorage.getItem("vs_acc_tab") || ""; } catch (_) {}
    const panelsFor = (tab) => Array.from(document.querySelectorAll(`.acc-panels > [data-tab="${tab}"]`));
    const isSignedIn = () => notifyPanel && !notifyPanel.classList.contains("hidden");
    function syncAccTabs() {
      if (!accTabs) return;
      const signedIn = isSignedIn();
      const privacy = document.getElementById("privacy-panel");
      if (privacy) privacy.classList.toggle("hidden", !signedIn);
      const present = signedIn ? TAB_ORDER.filter((tab) => panelsFor(tab).some((el) => !el.classList.contains("hidden"))) : [];
      if (!present.includes(activeTab)) activeTab = present[0] || "";
      accTabs.classList.toggle("hidden", !signedIn || present.length < 2);
      accTabs.textContent = "";
      present.forEach((tab) => {
        const b = document.createElement("button");
        b.type = "button"; b.setAttribute("role", "tab"); b.dataset.tab = tab;
        b.className = "acc-tab" + (tab === activeTab ? " active" : "");
        b.setAttribute("aria-selected", tab === activeTab ? "true" : "false");
        b.textContent = t("acc2_tab_" + tab) + (tab === "admin" && pendingCount ? ` (${pendingCount})` : "");
        b.addEventListener("click", () => {
          activeTab = tab;
          try { sessionStorage.setItem("vs_acc_tab", tab); } catch (_) {}
          syncAccTabs();
          if (tab === "admin" && activeActorRole === "SUPERADMIN") loadSuperAdminDashboard().catch(() => {});
        });
        accTabs.appendChild(b);
      });
      document.getElementById("acc-auth")?.classList.toggle("acc-off", signedIn);
      TAB_ORDER.forEach((tab) => panelsFor(tab).forEach((el) => el.classList.toggle("acc-off", !signedIn || tab !== activeTab)));
    }
    const accObserver = new MutationObserver(() => syncAccTabs());
    ["notify-settings-panel", "mfa-settings-panel", "superadmin-dashboard-panel", "admin-users-panel"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) accObserver.observe(el, { attributes: true, attributeFilter: ["class"] });
    });
    window.addEventListener("vs:lang-changed", () => { syncAccTabs(); refreshAccountStatus().catch(() => {}); });
    document.querySelectorAll("[data-acc-switch]").forEach((b) => {
      b.addEventListener("click", () => {
        const toRegister = b.dataset.accSwitch === "register";
        document.getElementById("acc-card-login")?.classList.toggle("acc-off", toRegister);
        document.getElementById("acc-card-register")?.classList.toggle("acc-off", !toRegister);
        document.getElementById(toRegister ? "reg_username" : "login_username")?.focus();
      });
    });
    syncAccTabs();
    // Keep the owner's approval queue current without a page refresh.
    const refreshQueue = () => { if (activeActorRole === "SUPERADMIN" && !document.hidden) loadSuperAdminDashboard().catch(() => {}); };
    setInterval(refreshQueue, 30000);
    document.addEventListener("visibilitychange", refreshQueue);

    function renderAuthValidationErrors(form, errBox, err, fallbackMsg) {
      form.querySelectorAll(".field-error").forEach((el) => (el.textContent = ""));
      const details = [];
      if (err && err.fieldErrors) {
        Object.entries(err.fieldErrors).forEach(([field, msg]) => {
          const span = form.querySelector(`[data-err="${field}"]`);
          if (span) span.textContent = msg;
          if (msg) details.push(msg);
        });
      }
      if (errBox) {
        errBox.textContent = details.length ? details.join(" ") : (err && err.message) || fallbackMsg;
        errBox.classList.remove("hidden");
      }
    }

    const loginFormEl = document.getElementById("login-form");
    const loginTotpRow = document.getElementById("login-totp-row");
    const loginTotpInput = document.getElementById("login_totp_code");
    loginFormEl.addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("login-form-error");
      const submitBtn = loginFormEl.querySelector('button[type="submit"]');
      errBox.classList.add("hidden");
      loginFormEl.querySelectorAll(".field-error").forEach((el) => (el.textContent = ""));
      await withButtonBusy(submitBtn, t("busy_signing_in"), async () => {
        try {
          const res = await apiFetch("/api/auth/login", {
            method: "POST",
            body: JSON.stringify({
              username: document.getElementById("login_username").value,
              password: document.getElementById("login_password").value,
              totp_code: loginTotpInput ? loginTotpInput.value.trim() : "",
            }),
          });
          if (res.mfa_required) {
            if (loginTotpRow) loginTotpRow.classList.remove("hidden");
            if (loginTotpInput) loginTotpInput.focus();
            showToast("Enter your 6-digit authenticator code");
            return;
          }
          if (loginTotpRow) loginTotpRow.classList.add("hidden");
          if (loginTotpInput) loginTotpInput.value = "";
          updateCsrfToken(res.csrf_token);
          await refreshAccountStatus(true);
        } catch (err) {
          renderAuthValidationErrors(loginFormEl, errBox, err, "Sign in failed.");
        }
      });
    });

    const btnMfaSetup = document.getElementById("btn-mfa-setup");
    const btnMfaDisable = document.getElementById("btn-mfa-disable");
    const btnMfaVerify = document.getElementById("btn-mfa-verify");
    const btnMfaCopy = document.getElementById("btn-mfa-copy");
    const mfaSetupBox = document.getElementById("mfa-setup-box");
    const mfaSecretCode = document.getElementById("mfa-secret-code");
    const mfaVerifyInput = document.getElementById("mfa-verify-code");
    const mfaSetupErr = document.getElementById("mfa-setup-error");
    const mfaDisableBox = document.getElementById("mfa-disable-box");
    const mfaDisableInput = document.getElementById("mfa-disable-code");
    const btnMfaDisableConfirm = document.getElementById("btn-mfa-disable-confirm");
    const mfaDisableErr = document.getElementById("mfa-disable-error");
    if (btnMfaCopy && mfaSecretCode) {
      btnMfaCopy.addEventListener("click", async () => {
        const key = (mfaSecretCode.textContent || "").trim();
        if (!key) return;
        try {
          await navigator.clipboard.writeText(key);
          showToast("Authenticator key copied");
        } catch {
          showToast("Copy failed — please select and copy the key manually.");
        }
      });
    }
    if (btnMfaSetup) {
      btnMfaSetup.addEventListener("click", async () => {
        try {
          const res = await apiFetch("/api/auth/mfa/setup", { method: "POST", body: JSON.stringify({}) });
          if (mfaSecretCode) mfaSecretCode.textContent = res.secret || "";
          if (mfaSetupBox) mfaSetupBox.classList.remove("hidden");
          if (mfaVerifyInput) mfaVerifyInput.focus();
        } catch (err) {
          showToast(err.message || "Unable to start MFA setup.");
        }
      });
    }
    if (btnMfaVerify) {
      btnMfaVerify.addEventListener("click", async () => {
        if (mfaSetupErr) mfaSetupErr.textContent = "";
        try {
          await apiFetch("/api/auth/mfa/verify-setup", {
            method: "POST",
            body: JSON.stringify({ totp_code: mfaVerifyInput ? mfaVerifyInput.value.trim() : "" }),
          });
          if (mfaSetupBox) mfaSetupBox.classList.add("hidden");
          if (mfaVerifyInput) mfaVerifyInput.value = "";
          showToast("Authenticator MFA enabled");
          await refreshAccountStatus(true);
        } catch (err) {
          if (mfaSetupErr) mfaSetupErr.textContent = err.message || "Invalid code.";
        }
      });
    }
    if (btnMfaDisable) {
      btnMfaDisable.addEventListener("click", () => {
        if (mfaDisableErr) mfaDisableErr.textContent = "";
        if (mfaDisableBox) mfaDisableBox.classList.toggle("hidden");
        if (mfaDisableBox && !mfaDisableBox.classList.contains("hidden") && mfaDisableInput) {
          mfaDisableInput.focus();
        }
      });
    }
    if (btnMfaDisableConfirm) {
      btnMfaDisableConfirm.addEventListener("click", async () => {
        if (mfaDisableErr) mfaDisableErr.textContent = "";
        try {
          await apiFetch("/api/auth/mfa/disable", {
            method: "POST",
            body: JSON.stringify({ totp_code: mfaDisableInput ? mfaDisableInput.value.trim() : "" }),
          });
          if (mfaDisableBox) mfaDisableBox.classList.add("hidden");
          if (mfaDisableInput) mfaDisableInput.value = "";
          showToast("Authenticator MFA disabled");
          await refreshAccountStatus(true);
        } catch (err) {
          if (mfaDisableErr) mfaDisableErr.textContent = err.message || "Unable to disable MFA.";
        }
      });
    }

    function b64urlToBuf(b64url) {
      const pad = "=".repeat((4 - (b64url.length % 4)) % 4);
      const bin = atob(b64url.replace(/-/g, "+").replace(/_/g, "/") + pad);
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      return bytes.buffer;
    }

    function bufToB64url(buf) {
      const bytes = new Uint8Array(buf);
      let bin = "";
      for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
      return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    }

    async function refreshPasskeyList() {
      const listEl = document.getElementById("passkey-list");
      if (!listEl) return;
      try {
        const res = await apiFetch("/api/auth/passkey/list", { method: "POST", body: JSON.stringify({}) });
        const keys = res.passkeys || [];
        if (!keys.length) {
          listEl.textContent = "No passkeys registered yet.";
          return;
        }
        listEl.innerHTML = keys
          .map(
            (k) =>
              `<div class="input-row"><span>${esc(k.label)} (${esc(String(k.created_at || "").slice(0, 10))})</span><button type="button" class="btn btn-secondary btn-sm btn-passkey-del" data-id="${k.id}">Remove</button></div>`
          )
          .join("");
        listEl.querySelectorAll(".btn-passkey-del").forEach((btn) => {
          btn.addEventListener("click", async () => {
            await apiFetch("/api/auth/passkey/delete", {
              method: "POST",
              body: JSON.stringify({ id: Number(btn.getAttribute("data-id")) }),
            });
            showToast("Passkey removed");
            await refreshPasskeyList();
          });
        });
      } catch {
        listEl.textContent = "";
      }
    }

    const btnPasskeyRegister = document.getElementById("btn-passkey-register");
    if (btnPasskeyRegister) {
      btnPasskeyRegister.addEventListener("click", async () => {
        if (!window.PublicKeyCredential) {
          showToast("Passkeys / WebAuthn are not supported in this browser.");
          return;
        }
        try {
          const optRes = await apiFetch("/api/auth/passkey/register-options", { method: "POST", body: JSON.stringify({}) });
          const pub = optRes.options;
          pub.challenge = b64urlToBuf(pub.challenge);
          pub.user.id = b64urlToBuf(pub.user.id);
          if (Array.isArray(pub.excludeCredentials)) {
            pub.excludeCredentials = pub.excludeCredentials.map((c) => ({ ...c, id: b64urlToBuf(c.id) }));
          }
          const cred = await navigator.credentials.create({ publicKey: pub });
          const payload = {
            label: navigator.platform || "Device Passkey",
            credential: {
              id: cred.id,
              rawId: bufToB64url(cred.rawId),
              type: cred.type,
              response: {
                attestationObject: bufToB64url(cred.response.attestationObject),
                clientDataJSON: bufToB64url(cred.response.clientDataJSON),
              },
            },
          };
          await apiFetch("/api/auth/passkey/register-verify", { method: "POST", body: JSON.stringify(payload) });
          showToast("Passkey / Fingerprint registered");
          await refreshPasskeyList();
        } catch (err) {
          showToast(err.message || "Passkey registration cancelled or failed.");
        }
      });
    }

    const btnPasskeyLogin = document.getElementById("btn-passkey-login");
    if (btnPasskeyLogin) {
      btnPasskeyLogin.addEventListener("click", async () => {
        if (!window.PublicKeyCredential) {
          showToast("Passkeys / WebAuthn are not supported in this browser.");
          return;
        }
        try {
          const optRes = await apiFetch("/api/auth/passkey/login-options", { method: "POST", body: JSON.stringify({}) });
          const pub = optRes.options;
          pub.challenge = b64urlToBuf(pub.challenge);
          if (Array.isArray(pub.allowCredentials)) {
            pub.allowCredentials = pub.allowCredentials.map((c) => ({ ...c, id: b64urlToBuf(c.id) }));
          }
          const cred = await navigator.credentials.get({ publicKey: pub });
          const payload = {
            credential: {
              id: cred.id,
              rawId: bufToB64url(cred.rawId),
              type: cred.type,
              response: {
                authenticatorData: bufToB64url(cred.response.authenticatorData),
                clientDataJSON: bufToB64url(cred.response.clientDataJSON),
                signature: bufToB64url(cred.response.signature),
                userHandle: cred.response.userHandle ? bufToB64url(cred.response.userHandle) : null,
              },
            },
          };
          const res = await apiFetch("/api/auth/passkey/login-verify", { method: "POST", body: JSON.stringify(payload) });
          if (res.csrf_token) setCsrfToken(res.csrf_token);
          showToast("Signed in with Passkey");
          await refreshAccountStatus(true);
          await refreshPasskeyList();
        } catch (err) {
          showToast(err.message || "Passkey sign-in failed.");
        }
      });
    }
    const btnSaveMfaPolicy = document.getElementById("btn-save-mfa-policy");
    const superMfaSelect = document.getElementById("superadmin-mfa-policy");
    const superMfaStatus = document.getElementById("superadmin-mfa-status");
    if (btnSaveMfaPolicy && superMfaSelect) {
      btnSaveMfaPolicy.addEventListener("click", async () => {
        try {
          const res = await apiFetch("/api/superadmin/mfa-policy", {
            method: "POST",
            body: JSON.stringify({ mfa_policy: superMfaSelect.value }),
          });
          if (superMfaStatus) superMfaStatus.textContent = `Saved: ${res.mfa_policy}`;
          showToast(`Platform MFA policy set to ${res.mfa_policy}`);
        } catch (err) {
          showToast(err.message || "Failed to update MFA policy.");
        }
      });
    }

    const registerFormEl = document.getElementById("register-form");
    registerFormEl.addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("register-form-error");
      const submitBtn = registerFormEl.querySelector('button[type="submit"]');
      errBox.classList.add("hidden");
      registerFormEl.querySelectorAll(".field-error").forEach((el) => (el.textContent = ""));
      await withButtonBusy(submitBtn, t("busy_creating"), async () => {
        try {
          const res = await apiFetch("/api/auth/register", {
            method: "POST",
            body: JSON.stringify({
              username: document.getElementById("reg_username").value,
              display_name: document.getElementById("reg_display").value,
              role: document.getElementById("reg_role").value,
              is_senior: Boolean((document.getElementById("reg_senior") || {}).checked),
              admin_invite_code: (document.getElementById("reg_admin_code") || {}).value || "",
              email: (document.getElementById("reg_email") || {}).value || "",
              phone: (document.getElementById("reg_phone") || {}).value || "",
              notify_channel: (document.getElementById("reg_notify_channel") || {}).value || "",
              password: document.getElementById("reg_password").value,
            }),
          });
          updateCsrfToken(res.csrf_token);
          await refreshAccountStatus(true);
        } catch (err) {
          renderAuthValidationErrors(registerFormEl, errBox, err, "Registration failed.");
        }
      });
    });

    if (notifyForm) {
      notifyForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const submitBtn = notifyForm.querySelector('button[type="submit"]');
        if (notifyStatus) notifyStatus.classList.add("hidden");
        await withButtonBusy(submitBtn, t("busy_saving"), async () => {
          try {
            const res = await apiFetch("/api/account/notifications", {
              method: "POST",
              body: JSON.stringify({
                email: document.getElementById("prof_email").value,
                phone: document.getElementById("prof_phone").value,
                notify_channel: document.getElementById("prof_notify_channel").value,
              }),
            });
            if (notifyStatus) {
              notifyStatus.textContent = `Notification settings saved (${res.user.notify_channel}).`;
              notifyStatus.classList.remove("hidden");
            }
            renderNotificationOutbox(res.notifications || [], res.pagination);
          } catch (err) {
            if (notifyStatus) {
              notifyStatus.textContent = err.message || "Could not save notification settings.";
              notifyStatus.classList.remove("hidden");
            }
          }
        });
      });
    }

    const btnTestNotify = document.getElementById("btn-send-test-notify");
    if (btnTestNotify) {
      btnTestNotify.addEventListener("click", async () => {
        if (notifyStatus) notifyStatus.classList.add("hidden");
        await withButtonBusy(btnTestNotify, t("busy_sending"), async () => {
          try {
            const res = await apiFetch("/api/notifications/test", { method: "POST", body: "{}" });
            if (notifyStatus) {
              notifyStatus.textContent = `Dispatched ${res.sent.length} notification(s) via configured channel(s).`;
              notifyStatus.classList.remove("hidden");
            }
            renderNotificationOutbox(res.notifications || [], res.pagination);
          } catch (err) {
            if (notifyStatus) {
              notifyStatus.textContent = err.message || "Test notification failed.";
              notifyStatus.classList.remove("hidden");
            }
          }
        });
      });
    }

    const selfDelForm = document.getElementById("self-delete-form");
    const selfDelStatus = document.getElementById("self-delete-status");
    if (selfDelForm) {
      selfDelForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const submitBtn = selfDelForm.querySelector('button[type="submit"]');
        if (selfDelStatus) selfDelStatus.classList.add("hidden");
        const pwEl = document.getElementById("self-delete-password");
        const pw = pwEl ? pwEl.value : "";
        await withButtonBusy(submitBtn, t("busy_deleting"), async () => {
          try {
            const res = await apiFetch("/api/account/delete", {
              method: "POST",
              body: JSON.stringify(pwEl && pwEl.dataset.mode === "email" ? { confirm_email: pw } : { password: pw }),
            });
            if (pwEl) pwEl.value = "";
            updateCsrfToken(res.csrf_token);
            await refreshAccountStatus(true);
          } catch (err) {
            if (selfDelStatus) {
              selfDelStatus.textContent = err.message || "Unable to erase account.";
              selfDelStatus.classList.remove("hidden");
            }
          }
        });
      });
    }

    onAccountRefreshHook = () => refreshAccountStatus(true);
    refreshAccountStatus();
    return;
  }

  // ======================== HOME PLANNER LOGIC ========================
  const lumpForm = document.getElementById("lump-form");
  const goalsForm = document.getElementById("goals-form");
  /* Phase 2: /plan 4-Step Wizard */
(function initPlanWizard() {
  const shell = document.querySelector(".wizard-shell");
  if (!shell) return;

  const state = {
    step: 1,
    goal: "income",
    amount: 1000000,
    stepUp: 10,
    months: 36,
    senior: false,
    tax: 20,
    policy: "NEUTRAL",
    banks: [],
  };

  function compactINR(n) {
    const v = Number(n || 0);
    const lg = i18n.getLang();
    if (lg !== "en") {
      if (v >= 10000000) return "₹" + tpl("plnt_unit_cr", { n: (v / 10000000).toFixed(2) });
      if (v >= 100000) return "₹" + tpl("plnt_unit_l", { n: (v / 100000).toFixed(1) });
      if (v >= 1000) return "₹" + tpl("plnt_unit_k", { n: Math.round(v / 1000) });
    }
    if (v >= 10000000) return `₹${(v / 10000000).toFixed(2)}Cr`;
    if (v >= 100000) return `₹${(v / 100000).toFixed(1)}L`;
    if (v >= 1000) return `₹${Math.round(v / 1000)}k`;
    return `₹${Math.round(v).toLocaleString("en-IN")}`;
  }

  function trackFunnel(eventName, stepNum) {
    if (localStorage.getItem("dl_analytics_consent") !== "yes") return;
    fetch("/api/analytics", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken || "" },
      body: JSON.stringify({ event: eventName, step: Number(stepNum) }),
    }).catch(() => {});
  }

  function syncUrlAndStorage(push = true) {
    sessionStorage.setItem("vs_wizard_state", JSON.stringify(state));
    const qs = new URLSearchParams({
      goal: state.goal,
      amt: String(state.amount),
      dur: String(state.months),
      sr: state.senior ? "1" : "0",
      step: String(state.step),
    });
    const url = `/plan?${qs.toString()}`;
    if (push) history.pushState({ step: state.step }, "", url);
    else history.replaceState({ step: state.step }, "", url);
  }

  function showStep(stepNum, push = true) {
    state.step = Math.max(1, Math.min(4, Number(stepNum) || 1));
    [1, 2, 3, 4].forEach((n) => {
      const el = document.getElementById(`wiz-step-${n}`);
      if (el) el.classList.toggle("hidden", n !== state.step);
    });
    const progWrap = document.querySelector(".wizard-progress-wrap");
    if (progWrap) progWrap.classList.toggle("hidden", state.step === 4);
    const fill = document.getElementById("wizard-progress-fill");
    const bar = document.querySelector(".wizard-progress-bar");
    const live = document.getElementById("wizard-live-status");
    const labels = [t("plnt_st_goal"), t("plnt_st_amount"), t("plnt_st_duration"), t("plnt_st_plan")];
    if (fill) fill.style.width = `${state.step * 25}%`;
    if (bar) bar.setAttribute("aria-valuenow", String(state.step));
    if (live) live.textContent = tpl("plnt_step_n", { n: state.step, label: labels[state.step - 1] });
    syncUrlAndStorage(push);
    trackFunnel("wizard_step_viewed", state.step);
    const activeH1 = document.querySelector(`#wiz-step-${state.step} h1`);
    if (activeH1) activeH1.focus();
  }

  // Step 1: Goal cards
  document.querySelectorAll(".wizard-goal-card").forEach((card) => {
    card.addEventListener("click", () => {
      document.querySelectorAll(".wizard-goal-card").forEach((c) => {
        c.classList.remove("active");
        c.setAttribute("aria-pressed", "false");
      });
      card.classList.add("active");
      card.setAttribute("aria-pressed", "true");
      state.goal = card.dataset.goal || "income";
      const stepUpWrap = document.getElementById("wiz-stepup-wrap");
      const targetIncWrap = document.getElementById("wiz-target-income-wrap");
      const goalsBuilder = document.getElementById("wiz-goals-builder");
      const amtTitle = document.getElementById("wiz-amt-title");
      const amtLabel = document.getElementById("wiz-amt-label");
      const amtInp = document.getElementById("wiz-amount-input");
      const amtSlider = document.getElementById("wiz-amount-slider");
      if (targetIncWrap) targetIncWrap.classList.toggle("hidden", state.goal !== "income");
      if (goalsBuilder) goalsBuilder.classList.toggle("hidden", state.goal !== "goals");
      if (state.goal === "goals") {
        if (stepUpWrap) stepUpWrap.classList.remove("hidden");
        if (amtTitle) amtTitle.textContent = t("plnt_amt_title_goals");
        if (amtLabel) amtLabel.textContent = t("plnt_amt_lbl_goals");
        if (amtInp && Number(amtInp.value) > 200000) {
          state.amount = 35000;
          amtInp.value = "35000";
          if (amtSlider) { amtSlider.min = "5000"; amtSlider.max = "200000"; amtSlider.step = "5000"; amtSlider.value = "35000"; }
        }
      } else {
        if (stepUpWrap) stepUpWrap.classList.add("hidden");
        if (amtTitle) amtTitle.textContent = t("wiz_s2_h");
        if (amtLabel) amtLabel.textContent = t("plnt_amt_lbl");
        if (amtSlider) { amtSlider.min = "50000"; amtSlider.max = "5000000"; amtSlider.step = "50000"; }
      }
      const badge = document.getElementById("wiz-amount-compact");
      if (badge) badge.textContent = compactINR(state.amount);
    });
  });

  // Step 2: Amount + Slider + Senior
  const amtInp = document.getElementById("wiz-amount-input");
  const amtSlider = document.getElementById("wiz-amount-slider");
  const amtBadge = document.getElementById("wiz-amount-compact");
  const stepUpInp = document.getElementById("wiz-stepup-input");
  const stepUpVal = document.getElementById("wiz-stepup-val");
  const seniorToggle = document.getElementById("wiz-senior-toggle");

  // Goals builder: starts with one goal; add up to 3, remove any (keeps at least one).
  const goalListEl = document.getElementById("wiz-goals-list");
  const tt = (k, fb) => { const v = i18n.t(k); return v === k ? fb : v; };
  function refreshGoalRows() {
    if (!goalListEl) return;
    const rows = goalListEl.querySelectorAll(".wiz-goal-row");
    rows.forEach((r) => {
      const rm = r.querySelector(".wg-remove");
      if (rm) { rm.disabled = rows.length <= 1; rm.setAttribute("aria-label", tt("plnx_goal_remove", "Remove goal")); }
    });
    const addBtn = document.getElementById("btn-add-goal");
    if (addBtn) addBtn.disabled = rows.length >= 3;
    document.querySelectorAll(".goal-type-chip").forEach((c) => { c.disabled = rows.length >= 3; });
  }
  function addWizGoal(name, amt, yrs, quiet) {
    if (!goalListEl || goalListEl.querySelectorAll(".wiz-goal-row").length >= 3) return;
    const row = document.createElement("div");
    row.className = "input-row wiz-goal-row";
    const nm = document.createElement("input");
    nm.type = "text"; nm.className = "wg-name"; nm.value = name; nm.maxLength = 60;
    nm.setAttribute("aria-label", "Goal name");
    const am = document.createElement("input");
    am.type = "number"; am.className = "wg-amt tabular-nums"; am.value = String(amt); am.min = "5000"; am.step = "5000";
    am.setAttribute("aria-label", "Goal cost");
    const sel = document.createElement("select");
    sel.className = "wg-yrs"; sel.setAttribute("aria-label", "Every N years");
    [1, 2, 3, 5].forEach((y) => { const o = document.createElement("option"); o.value = String(y); o.textContent = tpl("plnt_every_y", { n: y }); if (y === Number(yrs)) o.selected = true; sel.appendChild(o); });
    const rm = document.createElement("button");
    rm.type = "button"; rm.className = "btn btn-secondary btn-sm wg-remove"; rm.textContent = "✕";
    row.append(nm, am, sel, rm);
    goalListEl.appendChild(row);
    refreshGoalRows();
    if (!quiet) nm.focus();
  }
  goalListEl?.addEventListener("click", (e) => {
    const rm = e.target.closest && e.target.closest(".wg-remove");
    if (!rm || rm.disabled) return;
    const rows = goalListEl.querySelectorAll(".wiz-goal-row");
    if (rows.length <= 1) return;
    rm.closest(".wiz-goal-row").remove();
    refreshGoalRows();
    document.getElementById("btn-add-goal")?.focus();
  });
  document.getElementById("btn-add-goal")?.addEventListener("click", () => addWizGoal("Custom", 150000, 2));
  document.querySelectorAll(".goal-type-chip").forEach((c) => {
    c.addEventListener("click", () => addWizGoal(c.dataset.gname || "Goal", Number(c.dataset.gamt || 100000), Number(c.dataset.gyrs || 2)));
  });
  refreshGoalRows();
  window.addEventListener("vs:lang-changed", refreshGoalRows);
  window.addEventListener("vs:lang-changed", () => {
    // Re-apply the parts of the wizard that JS writes (titles, step label, results text).
    const isGoalsMode = state.goal === "goals";
    const tl = document.getElementById("wiz-amt-title"), lb = document.getElementById("wiz-amt-label");
    if (tl) tl.textContent = isGoalsMode ? t("plnt_amt_title_goals") : t("wiz_s2_h");
    if (lb) lb.textContent = isGoalsMode ? t("plnt_amt_lbl_goals") : t("plnt_amt_lbl");
    const live = document.getElementById("wizard-live-status");
    const labs = [t("plnt_st_goal"), t("plnt_st_amount"), t("plnt_st_duration"), t("plnt_st_plan")];
    if (live && state.step >= 1 && state.step <= 4) live.textContent = tpl("plnt_step_n", { n: state.step, label: labs[state.step - 1] });
    if (state.step === 4 && lastPlanRaw) renderResults(lastPlanRaw);
  });

  if (amtInp && amtSlider) {
    let hintTimer = null;
    const syncIncomeHint = () => {
      if (state.goal !== "income") return;
      clearTimeout(hintTimer);
      hintTimer = setTimeout(async () => {
        const hint = document.getElementById("wiz-income-hint");
        const tVal = Number((document.getElementById("wiz-target-income")?.value || "").trim() || 0);
        try {
          const r = await apiFetch("/api/plan/feasibility", {
            method: "POST",
            body: JSON.stringify({ corpus_inr: state.amount, expected_monthly_income_inr: tVal, horizon_months: state.months, tax_slab_pct: state.tax, senior_citizen: state.senior }),
          });
          const f = r.feasibility || {};
          const maxSus = Math.round(f.max_pure_interest_net_inr || 0);
          if (hint) {
            hint.textContent = tVal > maxSus && maxSus > 0
              ? tpl("plnt_inc_over", { n: maxSus.toLocaleString("en-IN") })
              : tpl("plnt_inc_ok", { n: maxSus.toLocaleString("en-IN") });
          }
        } catch {}
      }, 350);
    };
    document.getElementById("wiz-target-income")?.addEventListener("input", syncIncomeHint);
    amtInp.addEventListener("input", () => {
      state.amount = Math.max(5000, Number(amtInp.value || 5000));
      amtSlider.value = String(Math.min(Number(amtSlider.max), state.amount));
      if (amtBadge) amtBadge.textContent = compactINR(state.amount);
      syncIncomeHint();
    });
    amtSlider.addEventListener("input", () => {
      state.amount = Number(amtSlider.value);
      amtInp.value = String(state.amount);
      if (amtBadge) amtBadge.textContent = compactINR(state.amount);
      syncIncomeHint();
    });
  }
  if (stepUpInp) {
    stepUpInp.addEventListener("input", () => {
      state.stepUp = Number(stepUpInp.value || 0);
      if (stepUpVal) stepUpVal.textContent = `${state.stepUp}%`;
    });
  }
  if (seniorToggle) {
    seniorToggle.addEventListener("change", () => {
      state.senior = Boolean(seniorToggle.checked);
    });
  }

  // Step 3: Duration
  const customMonths = document.getElementById("wiz-months-custom");
  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.months = Number(btn.dataset.months || 36);
      if (customMonths) customMonths.value = String(state.months);
    });
  });
  if (customMonths) {
    customMonths.addEventListener("input", () => {
      state.months = Math.max(6, Math.min(120, Number(customMonths.value || 36)));
    });
  }

  // Step Navigation
  document.getElementById("wiz-next-1")?.addEventListener("click", () => showStep(2));
  document.getElementById("wiz-back-2")?.addEventListener("click", () => showStep(1));
  document.getElementById("wiz-next-2")?.addEventListener("click", () => {
    if (state.goal === "goals") {
      document.getElementById("wiz-step-2")?.classList.add("hidden");
      document.getElementById("wiz-step-goals")?.classList.remove("hidden");
      document.querySelector("#wiz-step-goals h1")?.focus();
    } else {
      showStep(3);
    }
  });
  document.getElementById("wiz-back-goals")?.addEventListener("click", () => {
    document.getElementById("wiz-step-goals")?.classList.add("hidden");
    showStep(2);
  });
  document.getElementById("wiz-submit-goals")?.addEventListener("click", () => {
    const errEl = document.getElementById("wiz-goals-error");
    if (errEl) errEl.textContent = "";
    const rows = Array.from(document.querySelectorAll(".wiz-goal-row"));
    for (const r of rows) {
      const nm = (r.querySelector(".wg-name")?.value || "").trim();
      const amt = Number(r.querySelector(".wg-amt")?.value || 0);
      if (!nm) { if (errEl) errEl.textContent = tt("plnx_goal_name_err", "Enter a name for every goal."); return; }
      if (amt < 5000) { if (errEl) errEl.textContent = tt("plnx_goal_amt_err", "Each goal cost must be at least ₹5,000."); return; }
    }
    document.getElementById("wiz-step-goals")?.classList.add("hidden");
    runPlan();
  });
  document.getElementById("wiz-back-3")?.addEventListener("click", () => showStep(2));
  document.getElementById("btn-wiz-restart")?.addEventListener("click", () => {
    document.getElementById("restart-confirm-bar")?.classList.remove("hidden");
  });
  document.getElementById("btn-wiz-restart-no")?.addEventListener("click", () => {
    document.getElementById("restart-confirm-bar")?.classList.add("hidden");
  });
  document.getElementById("btn-wiz-restart-yes")?.addEventListener("click", () => {
    document.getElementById("restart-confirm-bar")?.classList.add("hidden");
    showStep(1);
  });

  let lastPlanRaw = null;
  function renderResults(raw) {
    lastPlanRaw = raw;
    const data = (raw && raw.strategy) ? raw.strategy : (raw || {});
    const skel = document.getElementById("wiz-skeleton");
    const body = document.getElementById("wiz-results-body");
    const errCard = document.getElementById("res-error-card");
    if (skel) skel.classList.add("hidden");
    if (body) body.classList.remove("hidden");
    if (errCard) errCard.classList.add("hidden");

    const s = data.summary || {};
    const heroNum = document.getElementById("res-hero-number");
    const heroCap = document.getElementById("res-hero-caption");
    const assump = document.getElementById("res-assumptions-text");
    if (state.goal === "income") {
      if (heroNum) heroNum.textContent = tpl("plnt_hero_inc", { n: Math.round(s.monthly_net_income_inr || 0).toLocaleString("en-IN") });
      if (heroCap) {
        let cap = tpl("plnt_hero_inc_cap", { mat: compactINR(s.total_projected_maturity_inr), rate: s.weighted_avg_rate_pct || 0 });
        const wantInc = Number(document.getElementById("wiz-target-income")?.value || 0);
        const gotInc = Math.round(s.monthly_net_income_inr || 0);
        if (wantInc > 0 && gotInc > 0 && gotInc < wantInc * 0.995) {
          const needed = Math.ceil((state.amount * wantInc) / gotInc / 10000) * 10000;
          cap += tpl("plnt_hero_short", { want: Math.round(wantInc).toLocaleString("en-IN"), gap: (wantInc - gotInc).toLocaleString("en-IN"), need: compactINR(needed) });
        } else if (wantInc > 0 && gotInc >= wantInc * 0.995) {
          cap += tpl("plnt_hero_met", { want: Math.round(wantInc).toLocaleString("en-IN") });
        }
        heroCap.textContent = cap;
      }
      const recEl = document.getElementById("res-reconcile-line");
      if (recEl && s.monthly_gross_income_inr) {
        const gross = Math.round(s.monthly_gross_income_inr);
        const net = Math.round(s.monthly_net_income_inr || 0);
        const taxAmt = Math.max(0, gross - net);
        recEl.textContent = tpl("plnt_recon", { g: gross.toLocaleString("en-IN"), t: taxAmt.toLocaleString("en-IN"), n: net.toLocaleString("en-IN") });
      }
    } else if (state.goal === "growth") {
      if (heroNum) heroNum.textContent = tpl("plnt_hero_growth", { mat: compactINR(s.total_projected_maturity_inr) });
      if (heroCap) heroCap.textContent = tpl("plnt_hero_growth_cap", { rate: s.weighted_avg_rate_pct || 0, m: state.months });
    } else if (state.goal === "goals") {
      if (heroNum) heroNum.textContent = tpl("plnt_hero_goals", { n: compactINR(s.projected_5yr_surplus_corpus_inr || s.total_allocated_monthly_inr) });
      if (heroCap) heroCap.textContent = tpl("plnt_hero_goals_cap", { p: state.stepUp });
    }
    if (assump) {
      const rbiMap = { NEUTRAL: t("plnt_rbi_s_neutral"), RATE_CUT_EXPECTED: t("plnt_rbi_s_cut"), RATE_HIKE_EXPECTED: t("plnt_rbi_s_hike") };
      const rbiLabel = rbiMap[state.policy] || t("plnt_rbi_s_neutral");
      const goalLbl = state.goal === "income" ? t("plnt_goal_income") : state.goal === "growth" ? t("plnt_goal_growth") : t("plnt_goal_goals");
      const bankLbl = state.banks.length ? state.banks.map((b) => b.toUpperCase()).join(", ") : t("plnt_banks_auto");
      assump.innerHTML = `<div class="input-row" aria-label="Your inputs"><button type="button" class="chip" data-jump="1">${goalLbl}</button><button type="button" class="chip" data-jump="2">${compactINR(state.amount)}</button><button type="button" class="chip" data-jump="3">${state.months}m</button><button type="button" class="chip" data-jump="2">${state.senior ? "60+" : t("plnt_under60")}</button><button type="button" class="chip" id="btn-assump-banks">${bankLbl}</button></div><div class="muted">${tpl("plnt_assump_tail", { tax: state.tax, rbi: rbiLabel })}</div>`;
      assump.querySelectorAll("[data-jump]").forEach((b) => b.addEventListener("click", () => showStep(Number(b.dataset.jump))));
      document.getElementById("btn-assump-banks")?.addEventListener("click", () => document.getElementById("btn-wiz-tune")?.click());
    }

    const isGoals = state.goal === "goals";
    document.getElementById("res-visuals-lump")?.classList.toggle("hidden", isGoals);
    document.getElementById("res-visuals-goals")?.classList.toggle("hidden", !isGoals);

    const rawGoalsList = Array.isArray(data.goal_allocations)
      ? [...data.goal_allocations, ...(data.surplus_allocation ? [data.surplus_allocation] : [])]
      : [];
    const inst = (data.instruments || rawGoalsList).filter((x) => Number(x.principal_inr || x.amount_inr || x.monthly_rd_required_inr || x.monthly_rd_inr || 0) > 0);
    const planDeposits = inst.map((x, i) => ({
      letter: String.fromCharCode(65 + i),
      bank: x.bank_name || "Bank",
      tier: x.tier || "PSU",
      amount: Number(x.principal_inr || x.amount_inr || x.monthly_rd_required_inr || x.monthly_rd_inr || 0),
      tenure: Number(x.tenure_months || x.cadence_months || state.months),
      rate: Number(x.rate_pct ?? x.rd_rate_pct ?? x.interest_rate_pct ?? 0),
      payout: x.payout_mode ? (/^Monthly/i.test(String(x.payout_mode)) ? "Monthly" : "Cumulative") : state.goal === "income" ? "Monthly" : state.goal === "goals" ? "Monthly RD" : "Cumulative",
      goalName: x.goal_name || x.name || "",
    }));

    const payLbl = (p) => ({ Monthly: t("plnt_pay_monthly"), Cumulative: t("plnt_pay_cum"), "Monthly RD": t("plnt_pay_rd") }[p] || p);
    // ---- How this reaches your goal (rule-based, from the plan's own numbers) ----
    const howCard = document.getElementById("res-how"), howBody = document.getElementById("res-how-body");
    if (howCard && howBody) {
      const lines = [];
      const inr = (n) => Math.round(n || 0).toLocaleString("en-IN");
      const tenures = planDeposits.map((d) => d.tenure);
      if (state.goal === "income") {
        const net = Math.round(s.monthly_net_income_inr || 0);
        const want = Math.round(Number(document.getElementById("wiz-target-income")?.value || 0));
        if (want > 0 && net >= want * 0.995) lines.push(tpl("plnt_how_inc_met", { want: inr(want), net: inr(net) }));
        else if (want > 0 && net > 0) lines.push(tpl("plnt_how_inc_short", { want: inr(want), net: inr(net), gap: inr(want - net), need: compactINR(Math.ceil((state.amount * want) / net / 10000) * 10000) }));
        else lines.push(tpl("plnt_how_inc_none", { net: inr(net) }));
        const mon = planDeposits.filter((d) => d.payout === "Monthly"), cum = planDeposits.filter((d) => d.payout !== "Monthly");
        if (mon.length) lines.push(tpl("plnt_how_inc_mon", { amt: compactINR(mon.reduce((a, d) => a + d.amount, 0)), n: mon.length, gross: inr(s.monthly_gross_income_inr), tax: state.tax }));
        if (cum.length) lines.push(tpl("plnt_how_inc_cum", { amt: compactINR(cum.reduce((a, d) => a + d.amount, 0)), n: cum.length }));
        if (tenures.length) lines.push(tpl("plnt_how_inc_end", { m: state.months, first: Math.min(...tenures) }));
      } else if (state.goal === "growth") {
        const mat = Number(s.total_projected_maturity_inr || 0);
        lines.push(tpl("plnt_how_growth", { amt: compactINR(state.amount), mat: compactINR(mat), m: state.months, gain: compactINR(Math.max(0, mat - state.amount)) }));
        if (tenures.length) lines.push(tpl("plnt_how_growth_tip", { first: Math.min(...tenures), last: Math.max(...tenures) }));
      } else if (state.goal === "goals") {
        (data.goal_allocations || []).forEach((g) => {
          const covered = Number(g.projected_net_maturity_inr || 0) >= Number(g.future_target_inr || 0) * 0.995;
          lines.push({ goal: tpl("plnt_how_goal", {
            name: g.goal_name, today: compactINR(g.today_target_inr), future: compactINR(g.future_target_inr), infl: g.inflation_pct, cad: g.cadence_years,
            rd: inr(g.monthly_rd_required_inr), mo: g.cadence_months, bank: g.bank_name, rate: Number(g.rd_rate_pct || 0).toFixed(2),
            mat: compactINR(g.projected_net_maturity_inr), verdict: t(covered ? "plnt_how_covered" : "plnt_how_notcovered") }) });
        });
        const sur = data.surplus_allocation;
        if (sur && Number(sur.monthly_rd_required_inr) > 0) lines.push(tpl("plnt_how_surplus", { n: inr(sur.monthly_rd_required_inr) }));
        if (s.feasible_year_1) lines.push(tpl("plnt_how_fit", { sav: inr(s.year1_monthly_savings_inr), need: inr(s.total_monthly_goal_rd_inr) }));
        else lines.push(tpl("plnt_how_nofit", { sav: inr(s.year1_monthly_savings_inr), gap: inr(s.year1_shortfall_inr) }));
      }
      howBody.textContent = "";
      lines.forEach((ln) => {
        const p = document.createElement("p");
        if (ln && ln.goal) { p.className = "how-goal"; p.textContent = ln.goal; } else p.textContent = ln;
        howBody.appendChild(p);
      });
      howCard.classList.toggle("hidden", !lines.length);
    }
    const plainEl = document.getElementById("res-plain-summary");
    if (plainEl) {
      const nBanks = new Set(planDeposits.map((d) => d.bank)).size;
      const common = { amt: compactINR(state.amount), d: planDeposits.length, b: nBanks, m: state.months };
      plainEl.textContent = state.goal === "income"
        ? tpl("plnt_plain_income", Object.assign({ n: Math.round(s.monthly_net_income_inr || 0).toLocaleString("en-IN") }, common))
        : state.goal === "growth"
          ? tpl("plnt_plain_growth", Object.assign({ mat: compactINR(s.total_projected_maturity_inr) }, common))
          : tpl("plnt_plain_goals", common);
    }
    const whereSub = document.getElementById("res-where-sub");
    const whenSub = document.getElementById("res-when-sub");
    if (whereSub) whereSub.textContent = tpl("plnt_where_sub", { amt: compactINR(state.amount), n: planDeposits.length });
    const payKinds = new Set(planDeposits.map((d) => d.payout));
    if (whenSub) whenSub.textContent = state.goal === "income"
      ? (payKinds.has("Monthly") && payKinds.has("Cumulative")
        ? t("plnt_when_mixed")
        : payKinds.has("Cumulative") ? t("plnt_when_cum") : t("plnt_when_mon"))
      : t("plnt_when_grow");

    const donut = document.getElementById("res-donut-chart");
    if (donut && !isGoals) {
      const total = planDeposits.reduce((a, b) => a + b.amount, 0) || 1;
      const colors = ["var(--chart-1)", "var(--chart-2)", "var(--chart-3)", "var(--chart-4)"];
      let offset = 0;
      const top4 = planDeposits;
      const segs = top4.map((d, i) => {
        const pct = (d.amount / total) * 100;
        const el = `<circle data-dep="${d.letter}" r="15.9" cx="21" cy="21" fill="transparent" stroke="${colors[i % 4]}" stroke-width="6" stroke-dasharray="${pct} ${100 - pct}" stroke-dashoffset="${-offset}"></circle>`;
        offset += pct;
        return el;
      }).join("");
      const legend = top4.map((d, i) => {
        const pct = Math.round((d.amount / total) * 100);
        const isSfb = d.tier === "SFB";
        return `<div class="legend-row" data-dep="${d.letter}" tabindex="0"><span><i class="legend-dot legend-dot-${i % 4}"></i> <strong>${d.letter}</strong> · ${esc(d.bank)} (${pct}%)</span><span class="tabular-nums">${compactINR(d.amount)} · ${isSfb ? t("plnt_sfb_badge") : t("plnt_dicgc_badge")}</span></div>`;
      }).join("");
      const allSfb = planDeposits.length > 0 && planDeposits.every((d) => d.tier === "SFB");
      const anySfb = planDeposits.some((d) => d.tier === "SFB");
      const sfbNote = anySfb
        ? `<p class="muted">${allSfb ? t("plnt_sfb_all") : ""}${t("plnt_sfb_note")}</p>`
        : "";
      donut.innerHTML = `<div class="donut-layout"><svg viewBox="0 0 42 42" width="120" height="120" role="img" aria-label="${t("plnt_where")}">${segs}</svg><div class="donut-legend">${legend}</div></div>${sfbNote}`;
    }

    const ladder = document.getElementById("res-ladder-chart");
    if (ladder && !isGoals) {
      const maxM = Math.max(state.months || 36, ...planDeposits.map((d) => d.tenure), 1);
      ladder.innerHTML = planDeposits.map((d, i) => {
        const w = Math.max(15, Math.round((d.tenure / maxM) * 100));
        return `<div class="ladder-row" data-dep="${d.letter}" tabindex="0"><div class="ladder-meta"><span><i class="legend-dot legend-dot-${i % 4}"></i> <strong>${d.letter}</strong> · ${esc(d.bank)}</span><strong class="tabular-nums">${compactINR(d.amount)} · ${d.tenure}m</strong></div><svg width="100%" height="10" role="img" aria-label="${esc(d.bank)} ${d.tenure} months"><rect x="0" y="0" width="100%" height="10" rx="5" fill="var(--surface-2)"/><rect x="0" y="0" width="${w}%" height="10" rx="5" fill="var(--primary)"/></svg></div>`;
      }).join("");
    }

    const checklist = document.getElementById("res-checklist");
    if (checklist) {
      checklist.innerHTML = planDeposits.map((d, i) => {
        return `<details class="card" data-dep="${d.letter}"><summary><strong>${d.goalName ? `${d.letter} · ${tpl("plnt_open_rd", { g: esc(d.goalName), b: esc(d.bank) })}` : `${d.letter} · ${tpl("plnt_open_fd", { b: esc(d.bank) })}`}</strong><div class="muted tabular-nums">${compactINR(d.amount)} | ${d.tenure} ${t("plnt_mo")} | ${d.rate.toFixed(2)}%</div></summary><p class="muted">${tpl("plnt_payout_line", { p: payLbl(d.payout), t: esc(d.tier) })}</p>${d.amount < 25000 && !d.goalName ? `<p class="muted">${t("plnt_small_dep")}</p>` : ""}<button type="button" class="btn btn-secondary btn-sm btn-copy-dep" data-copy="${esc(d.bank)} | ${compactINR(d.amount)} | ${d.tenure}m | ${d.rate.toFixed(2)}%">${t("plnt_copy")}</button></details>`;
      }).join("");
      checklist.querySelectorAll(".btn-copy-dep").forEach((b) => {
        b.addEventListener("click", async () => {
          try { await navigator.clipboard.writeText(b.dataset.copy || ""); showToast(t("plnt_copied")); } catch {}
        });
      });
    }

    document.querySelectorAll("[data-dep]").forEach((el) => {
      el.addEventListener("click", () => {
        const letter = el.getAttribute("data-dep");
        document.querySelectorAll("[data-dep]").forEach((n) => n.classList.toggle("dep-active", n.getAttribute("data-dep") === letter));
      });
    });

    const stepChart = document.getElementById("res-stepup-chart");
    if (stepChart && isGoals) {
      const y1 = Math.round(state.amount);
      const bars = [0, 1, 2, 3].map((i) => Math.round(y1 * Math.pow(1 + state.stepUp / 100, i)));
      const maxB = Math.max(...bars, 1);
      const rects = bars.map((v, i) => {
        const h = Math.max(16, Math.round((v / maxB) * 56));
        const x = 14 + i * 56;
        const y = 70 - h;
        return `<rect x="${x}" y="${y}" width="36" height="${h}" fill="var(--chart-${(i % 4) + 1})" rx="4"/><text x="${x + 18}" y="${y - 4}" text-anchor="middle" font-size="9" fill="currentColor">${compactINR(v)}</text><text x="${x + 18}" y="84" text-anchor="middle" font-size="10" fill="currentColor">Y${i + 1}</text>`;
      }).join("");
      stepChart.innerHTML = `<svg viewBox="0 0 240 92" width="100%" height="96" role="img" aria-label="Monthly deposit vs goal cost across Years 1 to 4">${rects}<polyline points="32,48 88,42 144,36 200,28" fill="none" stroke="var(--accent)" stroke-width="2" stroke-dasharray="4 2"/></svg><div class="muted">Bars: Monthly deposit · Dashed line: Inflation-adjusted goal cost</div>`;
    }

    const mathPanel = document.getElementById("res-math-panel");
    if (mathPanel) {
      const rateStr = s.weighted_avg_rate_pct ? tpl("plnt_m_rate_avg", { r: s.weighted_avg_rate_pct }) : t("plnt_m_rate_rd");
      const taxStr = tpl(state.senior ? "plnt_m_tax_v_s" : "plnt_m_tax_v_u", { tax: state.tax });
      const matStr = s.total_projected_maturity_inr ? tpl("plnt_m_mat", { n: compactINR(s.total_projected_maturity_inr) }) : tpl("plnt_m_sur", { n: compactINR(s.projected_5yr_surplus_corpus_inr || 0) });
      mathPanel.innerHTML = `<div class="checklist-grid"><div><strong>${t("plnt_m_comp")}:</strong> ${t("plnt_m_comp_v")}</div><div><strong>${t("plnt_m_rate")}:</strong> ${rateStr}</div><div><strong>${t("plnt_m_tax")}:</strong> ${taxStr}</div><div><strong>${t("plnt_m_out")}:</strong> ${matStr}</div></div>`;
    }
  }

  async function runPlan() {
    showStep(4);
    const skel = document.getElementById("wiz-skeleton");
    const body = document.getElementById("wiz-results-body");
    const errCard = document.getElementById("res-error-card");
    if (skel) skel.classList.remove("hidden");
    if (body) body.classList.add("hidden");
    try {
      const goalRows = Array.from(document.querySelectorAll(".wiz-goal-row")).map((r) => ({
        name: (r.querySelector(".wg-name")?.value || "Goal").trim() || "Goal",
        target_amount_inr: Math.max(5000, Number(r.querySelector(".wg-amt")?.value || 100000)),
        cadence_years: Math.max(1, Number(r.querySelector(".wg-yrs")?.value || 1)),
        inflation_pct: 7.0,
      }));
      const targetInc = Number(document.getElementById("wiz-target-income")?.value || 5500);
      const endpoint = state.goal === "goals" ? "/api/plan/monthly-goals" : "/api/plan/lump-sum";
      const payload = state.goal === "goals"
        ? {
            monthly_savings_inr: state.amount,
            annual_step_up_pct: state.stepUp,
            tax_slab_pct: state.tax,
            senior_citizen: state.senior,
            policy_outlook: state.policy,
            selected_banks: state.banks,
            goals: goalRows.length ? goalRows : [{ name: "Target Goal", target_amount_inr: state.amount * 12, cadence_years: Math.max(1, Math.round(state.months / 12)), inflation_pct: 7.0 }],
          }
        : {
            corpus_inr: state.amount,
            expected_monthly_income_inr: state.goal === "income" ? targetInc : 0,
            horizon_months: state.months,
            tax_slab_pct: state.tax,
            senior_citizen: state.senior,
            policy_outlook: state.policy,
            selected_banks: state.banks,
          };
      const data = await apiFetch(endpoint, { method: "POST", body: JSON.stringify(payload) });
      renderResults(data);
      trackFunnel("wizard_completed", 4);
      trackFunnel("result_viewed", 4);
    } catch (err) {
      if (skel) skel.classList.add("hidden");
      if (body) body.classList.remove("hidden");
      if (errCard) errCard.classList.remove("hidden");
      const msg = document.getElementById("res-error-msg");
      if (msg) msg.textContent = err.message || t("plnt_no_banks");
    }
  }

  document.getElementById("wiz-submit")?.addEventListener("click", runPlan);
  document.getElementById("btn-reset-filters")?.addEventListener("click", () => {
    state.banks = [];
    runPlan();
  });

  // Save Plan
  document.getElementById("btn-wiz-save")?.addEventListener("click", () => {
    trackFunnel("plan_saved", 4);
    showToast("Saved on this device only — create an account to sync across devices");
  });

  // Sheets (NL, Tune, Info)
  function bindSheet(openId, sheetId, backdropId, closeId) {
    const sheet = document.getElementById(sheetId);
    const backdrop = document.getElementById(backdropId);
    const openBtn = document.getElementById(openId);
    const closeBtn = document.getElementById(closeId);
    const close = () => {
      sheet?.classList.add("hidden");
      backdrop?.classList.add("hidden");
      openBtn?.focus();
    };
    openBtn?.addEventListener("click", () => {
      sheet?.classList.remove("hidden");
      backdrop?.classList.remove("hidden");
      closeBtn?.focus();
    });
    closeBtn?.addEventListener("click", close);
    backdrop?.addEventListener("click", close);
    // Keyboard: Escape closes, Tab stays inside the open sheet.
    sheet?.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.preventDefault(); close(); return; }
      if (e.key !== "Tab") return;
      const f = Array.from(sheet.querySelectorAll("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])"))
        .filter((el) => !el.disabled && el.offsetParent !== null);
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    });
    return close;
  }

  document.querySelectorAll(".btn-wiz-fb").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiFetch("/api/feedback", { method: "POST", body: JSON.stringify({ helpful: btn.dataset.helpful === "true", comment: "" }) });
        showToast("Thanks for your feedback");
      } catch {}
    });
  });

  const closeHistory = bindSheet("btn-open-history", "history-sheet", "history-sheet-backdrop", "btn-close-history-sheet");
  document.getElementById("btn-open-history")?.addEventListener("click", async () => {
    const body = document.getElementById("history-sheet-body");
    if (body) body.textContent = t("plnt_loading");
    try {
      const sess = await apiFetch("/api/session");
      const hist = (sess.history || []).slice(0, 3);
      if (body) {
        body.innerHTML = hist.length
          ? hist.map((h) => `<div class="card"><strong>${esc(h.mode || t("plnt_hist_plan"))}</strong> · <span class="muted">${esc(String(h.created_at || "").slice(0, 10))}</span></div>`).join("")
          : `<p class="muted">${t("plnt_hist_none")}</p>`;
      }
    } catch {
      if (body) body.textContent = t("plnt_hist_err");
    }
  });
  document.getElementById("btn-history-reset")?.addEventListener("click", async () => {
    await apiFetch("/api/session/reset", { method: "POST", body: "{}" });
    closeHistory();
    showToast("Session data cleared");
  });
  const closeNl = bindSheet("btn-open-nl-sheet", "nl-sheet", "nl-sheet-backdrop", "btn-close-nl-sheet");
  const closeTune = bindSheet("btn-wiz-tune", "tune-sheet", "tune-sheet-backdrop", "btn-close-tune-sheet");
  document.getElementById("btn-tune-inline")?.addEventListener("click", () => document.getElementById("btn-wiz-tune")?.click());
  document.getElementById("btn-goals-banks")?.addEventListener("click", () => {
    document.getElementById("tune-sheet")?.classList.remove("hidden");
    document.getElementById("tune-sheet-backdrop")?.classList.remove("hidden");
    document.getElementById("bank-search-input")?.focus();
  });

  function updateBankPickerUI() {
    const checked = Array.from(document.querySelectorAll('input[name="tune_banks"]:checked'));
    state.banks = checked.map((c) => c.value);
    const step3Btn = document.getElementById("btn-step3-banks");
    if (step3Btn) {
      if (!state.banks.length) step3Btn.textContent = t("plnt_sel_auto");
      else {
        const names = state.banks.slice(0, 2).map((b) => b.toUpperCase());
        step3Btn.textContent = `Banks: ${names.join(", ")}${state.banks.length > 2 ? ` +${state.banks.length - 2}` : ""} ›`;
      }
    }
    const warn = document.getElementById("bank-dicgc-warn");
    if (warn) {
      const needed = Math.ceil(state.amount / 500000);
      if (state.banks.length > 0 && state.banks.length < needed && state.goal !== "goals") {
        warn.textContent = tpl("plnt_banks_need", { n: needed, amt: compactINR(state.amount) });
        warn.classList.remove("hidden");
      } else {
        warn.classList.add("hidden");
      }
    }
  }

  document.getElementById("bank-search-input")?.addEventListener("input", (e) => {
    const q = (e.target.value || "").trim().toLowerCase();
    const aliases = { hd: "hdfc", "state bank": "sbi", bob: "baroda", sfb: "small finance" };
    const needle = aliases[q] || q;
    let shown = 0;
    document.querySelectorAll('input[name="tune_banks"]').forEach((cb) => {
      const lbl = cb.closest("label");
      const txt = (lbl?.textContent || cb.value).toLowerCase();
      const match = !needle || txt.includes(needle) || cb.value.includes(needle);
      if (lbl) lbl.classList.toggle("hidden", !match);
      if (match) shown++;
    });
    const live = document.getElementById("bank-search-live");
    if (live) live.textContent = tpl("plnt_banks_shown", { n: shown });
  });

  document.getElementById("btn-reset-tune")?.addEventListener("click", () => {
    document.querySelectorAll('input[name="tune_banks"]').forEach((cb) => { cb.checked = false; });
    updateBankPickerUI();
  });

  document.querySelectorAll('input[name="tune_banks"]').forEach((cb) => {
    cb.addEventListener("change", updateBankPickerUI);
  });

  // ---- Describe it instead: check -> "here is what I understood" -> build ----
  const nlEl = (id) => document.getElementById(id);
  const nlErrText = (err) => {
    const code = err && err.code;
    if (code === "too_short" || code === "unsafe" || code === "off_topic") return tt("plnx_err_" + code, err.message);
    return err && err.message ? err.message : tt("plnx_err_generic", "Could not read that. Try including an amount and a duration.");
  };
  const nlShowCompose = () => { nlEl("nl-compose")?.classList.remove("hidden"); nlEl("nl-understood")?.classList.add("hidden"); nlEl("wiz-nl-input")?.focus(); };
  const nlFmt = (it) => {
    const inr = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");
    switch (it.key) {
      case "monthly_savings": return inr(it.value) + " / " + tt("plnx_u_month", "month");
      case "step_up": case "tax": return Number(it.value) + "%";
      case "amount": case "income": return inr(it.value) + (it.key === "income" ? " / " + tt("plnx_u_month", "month") : "");
      case "months": { const m = Number(it.value); return m % 12 === 0 ? (m / 12) + " " + tt("plnx_u_years", "years") : m + " " + tt("plnx_u_months", "months"); }
      case "senior": return it.value ? tt("plnx_yes", "Yes") : tt("plnx_no", "No");
      case "goals": return (it.value || []).map((g) => g.name + " " + inr(g.target) + " / " + g.every_years + "y").join("; ");
      default: return String(it.value);
    }
  };
  function nlRenderUnderstood(data) {
    const dl = nlEl("nl-u-list");
    if (!dl) return;
    dl.textContent = "";
    (data.items || []).forEach((it) => {
      const dt = document.createElement("dt");
      dt.textContent = tt("plnx_k_" + it.key, it.key);
      const dd = document.createElement("dd");
      dd.textContent = nlFmt(it);
      if (it.assumed) {
        const tag = document.createElement("span");
        tag.className = "nl-assumed";
        tag.textContent = tt("plnx_assumed", "assumed");
        dd.append(" ", tag);
      }
      dl.append(dt, dd);
    });
    nlEl("nl-compose")?.classList.add("hidden");
    nlEl("nl-understood")?.classList.remove("hidden");
    nlEl("btn-nl-build")?.focus();
  }
  let nlBusy = false;
  nlEl("wiz-nl-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (nlBusy) return;
    const txt = (nlEl("wiz-nl-input")?.value || "").trim();
    const errEl = nlEl("wiz-nl-error");
    if (errEl) errEl.textContent = "";
    if (txt.length < 6) { if (errEl) errEl.textContent = tt("plnx_err_too_short", "Please add an amount and how long."); return; }
    nlBusy = true;
    try {
      const data = await apiFetch("/api/plan/understand", { method: "POST", body: JSON.stringify({ prompt: txt }) });
      nlRenderUnderstood(data);
    } catch (err) {
      if (errEl) errEl.textContent = nlErrText(err);
    } finally { nlBusy = false; }
  });
  nlEl("btn-nl-edit")?.addEventListener("click", nlShowCompose);
  nlEl("btn-nl-build")?.addEventListener("click", async () => {
    if (nlBusy) return;
    const txt = (nlEl("wiz-nl-input")?.value || "").trim();
    const errEl = nlEl("wiz-nl-error");
    nlBusy = true;
    try {
      const res = await apiFetch("/api/plan/natural", { method: "POST", body: JSON.stringify({ prompt: txt }) });
      // Keep the wizard's state in step with what was actually built, so the results page reads correctly.
      const pi = res.parsed_input || {};
      if (res.parsed_mode === "monthly_goals") {
        state.goal = "goals";
        state.amount = Number(pi.monthly_savings_inr || state.amount);
        if (goalListEl && Array.isArray(pi.goals) && pi.goals.length) {
          goalListEl.textContent = "";
          pi.goals.slice(0, 3).forEach((g) => addWizGoal(g.name, g.target_amount_inr, [1, 2, 3, 5].reduce((a, b) => (Math.abs(b - g.cadence_years) < Math.abs(a - g.cadence_years) ? b : a)), true));
        }
        if (pi.annual_step_up_pct !== undefined) state.stepUp = Number(pi.annual_step_up_pct);
      } else {
        state.goal = Number(pi.expected_monthly_income_inr || 0) > 0 ? "income" : "growth";
        state.amount = Number(pi.corpus_inr || state.amount);
        if (pi.horizon_months) state.months = Number(pi.horizon_months);
        const ti = document.getElementById("wiz-target-income");
        if (ti) ti.value = state.goal === "income" ? String(Math.round(pi.expected_monthly_income_inr)) : "";
      }
      if (pi.tax_slab_pct !== undefined) state.tax = Number(pi.tax_slab_pct);
      state.senior = !!pi.senior_citizen;
      closeNl();
      nlShowCompose();
      showStep(4);
      renderResults(res);
    } catch (err) {
      nlShowCompose();
      if (errEl) errEl.textContent = nlErrText(err);
    } finally { nlBusy = false; }
  });

  // ---- Voice input (browser Web Speech API; opt-in; hidden when unsupported) ----
  (function initVoice() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    const btn = nlEl("btn-nl-mic");
    if (!SR || !btn) return;
    btn.classList.remove("hidden");
    nlEl("nl-voice-note")?.classList.remove("hidden");
    const status = nlEl("nl-voice-status");
    const input = nlEl("wiz-nl-input");
    let rec = null, listening = false, base = "";
    const setUi = (on, msg) => {
      listening = on;
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      btn.textContent = on ? tt("plnx_mic_stop", "Stop") : tt("plnx_mic", "Speak");
      if (status) status.textContent = msg || "";
    };
    btn.addEventListener("click", () => {
      if (listening && rec) { rec.stop(); return; }
      rec = new SR();
      const lg = i18n.getLang();
      rec.lang = lg === "hi" ? "hi-IN" : lg === "kn" ? "kn-IN" : "en-IN";
      rec.interimResults = true;
      rec.continuous = false;
      rec.maxAlternatives = 1;
      base = (input.value || "").trim();
      rec.onresult = (ev) => {
        let txt = "";
        for (let i = 0; i < ev.results.length; i++) txt += ev.results[i][0].transcript;
        input.value = ((base ? base + " " : "") + txt).slice(0, 350);
      };
      rec.onerror = (ev) => {
        const denied = ev.error === "not-allowed" || ev.error === "service-not-allowed";
        setUi(false, denied ? tt("plnx_voice_denied", "Microphone is blocked. Allow it in your browser, or type instead.") : tt("plnx_voice_err", "Could not hear that. Try again or type."));
      };
      rec.onend = () => { if (listening) setUi(false, ""); };
      try { rec.start(); setUi(true, tt("plnx_listening", "Listening…")); } catch (e) { setUi(false, tt("plnx_voice_err", "Could not hear that. Try again or type.")); }
    });
    window.addEventListener("vs:lang-changed", () => { if (rec && listening) rec.stop(); setUi(false, ""); });
  })();

  document.getElementById("btn-apply-tune")?.addEventListener("click", () => {
    state.tax = Number(document.getElementById("tune-tax")?.value || 20);
    state.policy = document.getElementById("tune-policy")?.value || "NEUTRAL";
    updateBankPickerUI();
    closeTune();
    if (state.step === 4) runPlan();
  });

  let infoOpener = null;
  const infoCopy = () => ({
    dicgc: [t("plnt_i_dicgc_t"), t("plnt_i_dicgc_b")],
    tds: [t("plnt_i_tds_t"), t("plnt_i_tds_b")],
    compounding: [t("plnt_i_comp_t"), t("plnt_i_comp_b")],
    disclaimer: [t("plnt_i_disc_t"), t("plnt_i_disc_b")],
  });
  document.querySelectorAll(".info-trigger").forEach((btn) => {
    btn.addEventListener("click", () => {
      const [ttl, bdy] = infoCopy()[btn.dataset.info] || ["", ""];
      const titleEl = document.getElementById("info-sheet-title");
      const bodyEl = document.getElementById("info-sheet-body");
      if (titleEl) titleEl.textContent = ttl;
      if (bodyEl) bodyEl.textContent = bdy;
      document.getElementById("info-sheet")?.classList.remove("hidden");
      document.getElementById("info-sheet-backdrop")?.classList.remove("hidden");
      infoOpener = btn;
      document.getElementById("btn-close-info-sheet")?.focus();
    });
  });
  document.getElementById("info-sheet")?.addEventListener("keydown", (e) => {
    if (e.key === "Escape") document.getElementById("btn-close-info-sheet")?.click();
  });
  document.getElementById("btn-close-info-sheet")?.addEventListener("click", () => {
    document.getElementById("info-sheet")?.classList.add("hidden");
    document.getElementById("info-sheet-backdrop")?.classList.add("hidden");
    if (infoOpener) infoOpener.focus();
  });
  document.getElementById("info-sheet-backdrop")?.addEventListener("click", () => {
    document.getElementById("info-sheet")?.classList.add("hidden");
    document.getElementById("info-sheet-backdrop")?.classList.add("hidden");
  });

  // Restore from URL query string
  const params = new URLSearchParams(window.location.search);
  if (params.has("step")) {
    const g = params.get("goal");
    if (g && ["income", "growth", "goals"].includes(g)) state.goal = g;
    const a = Number(params.get("amt"));
    if (a >= 5000 && a <= 100000000) state.amount = a;
    const d = Number(params.get("dur"));
    if (d >= 6 && d <= 120) state.months = d;
    state.senior = params.get("sr") === "1";
    const st = Number(params.get("step"));
    if (st === 4) runPlan();
    else showStep(st, false);
  } else {
    showStep(1, false);
  }
  window.addEventListener("popstate", (e) => {
    if (e.state && e.state.step) showStep(e.state.step, false);
  });
})();

  if (!lumpForm || !goalsForm) return;

  const loadingPill = document.getElementById("loading-pill");
  const resultsEmpty = document.getElementById("results-empty");
  const resultsContent = document.getElementById("results-content");
  const corpusInput = document.getElementById("corpus_inr");
  const corpusHint = document.getElementById("corpus_hint");
  const incomeInput = document.getElementById("expected_monthly_income_inr");
  const incomeHint = document.getElementById("income_hint");
  const incomeRealisticNote = document.getElementById("income_realistic_note");
  const horizonInput = document.getElementById("horizon_months");
  const horizonHint = document.getElementById("horizon_hint");
  const btnPurposeIncome = document.getElementById("btn-purpose-income");
  const btnPurposeGrowth = document.getElementById("btn-purpose-growth");
  const monthlyIncomeBox = document.getElementById("monthly-income-box");
  const growthModeNote = document.getElementById("growth-mode-note");
  let lumpPurpose = "income";

  function formatIndianWords(num) {
    const n = Number(num) || 0;
    if (n >= 10000000) return `${formatINR(n)} (${(n / 10000000).toFixed(2)} Cr)`;
    if (n >= 100000) return `${formatINR(n)} (${(n / 100000).toFixed(2)} Lakhs)`;
    return formatINR(n);
  }

  function updateLumpHints() {
    const corpus = Number((corpusInput && corpusInput.value) || 0);
    const inc = Number((incomeInput && incomeInput.value) || 0);
    const months = Number((horizonInput && horizonInput.value) || 36);
    const estMaxMonthly = Math.round(corpus * 0.006); // ~7.2% p.a. indicative monthly interest

    if (corpusHint) corpusHint.textContent = formatIndianWords(corpus);
    if (horizonHint) horizonHint.textContent = `${months} months (${(months / 12).toFixed(1)} Years)`;
    if (incomeHint) {
      incomeHint.textContent = `${formatINR(inc)}/mo`;
      incomeHint.classList.toggle("warn", inc > estMaxMonthly && estMaxMonthly > 0);
    }
    if (incomeRealisticNote) {
      if (inc > estMaxMonthly && estMaxMonthly > 0) {
        incomeRealisticNote.textContent = `Note: Pure FD interest on ${formatIndianWords(corpus)} is ~${formatINR(estMaxMonthly)}/mo; higher payout needs principal drawdown.`;
      } else {
        incomeRealisticNote.textContent = `Realistic pure FD interest on ${formatIndianWords(corpus)}: up to ~${formatINR(estMaxMonthly)}/mo`;
      }
    }
  }

  function setLumpPurpose(purpose) {
    lumpPurpose = purpose === "growth" ? "growth" : "income";
    if (btnPurposeIncome) btnPurposeIncome.classList.toggle("active", lumpPurpose === "income");
    if (btnPurposeGrowth) btnPurposeGrowth.classList.toggle("active", lumpPurpose === "growth");
    if (monthlyIncomeBox) monthlyIncomeBox.classList.toggle("hidden", lumpPurpose === "growth");
    if (growthModeNote) growthModeNote.classList.toggle("hidden", lumpPurpose === "income");
    if (lumpPurpose === "income" && incomeInput && Number(incomeInput.value) <= 0) {
      const corpus = Number((corpusInput && corpusInput.value) || 1000000);
      incomeInput.value = Math.max(500, Math.round((corpus * 0.0055) / 500) * 500);
    }
    updateLumpHints();
  }

  if (btnPurposeIncome) btnPurposeIncome.addEventListener("click", () => setLumpPurpose("income"));
  if (btnPurposeGrowth) btnPurposeGrowth.addEventListener("click", () => setLumpPurpose("growth"));
  if (corpusInput) corpusInput.addEventListener("input", updateLumpHints);
  if (incomeInput) incomeInput.addEventListener("input", updateLumpHints);
  if (horizonInput) horizonInput.addEventListener("input", updateLumpHints);

  document.querySelectorAll(".amt-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = document.getElementById(btn.dataset.target);
      if (target) {
        target.value = btn.dataset.val;
        updateLumpHints();
      }
    });
  });
  updateLumpHints();

  // Mode Tabs
  const tabLump = document.getElementById("tab-lump");
  const tabGoals = document.getElementById("tab-goals");
  function switchMode(mode) {
    if (mode === "monthly_goals") {
      tabLump.classList.remove("active");
      tabGoals.classList.add("active");
      tabLump.setAttribute("aria-selected", "false");
      tabGoals.setAttribute("aria-selected", "true");
      lumpForm.classList.add("hidden");
      goalsForm.classList.remove("hidden");
    } else {
      tabGoals.classList.remove("active");
      tabLump.classList.add("active");
      tabGoals.setAttribute("aria-selected", "false");
      tabLump.setAttribute("aria-selected", "true");
      goalsForm.classList.add("hidden");
      lumpForm.classList.remove("hidden");
    }
  }
  tabLump.addEventListener("click", () => switchMode("lump_sum"));
  tabGoals.addEventListener("click", () => switchMode("monthly_goals"));

  // Dynamic Goal Rows for Mode B
  const goalsRowsEl = document.getElementById("goals-rows");
  function addGoalRow(name = "", target = 100000, cadence = 1, inflation = 6.5) {
    const row = document.createElement("div");
    row.className = "goal-row";
    row.innerHTML = `
      <div><label>Goal Name</label><input type="text" class="g-name" maxlength="60" value="${esc(name)}" required /></div>
      <div><label>Today's Cost (₹)</label><input type="number" class="g-target" min="5000" max="50000000" step="1000" value="${esc(target)}" required /></div>
      <div><label>Every (Yrs)</label><input type="number" class="g-cadence" min="1" max="10" value="${esc(cadence)}" required /></div>
      <div><label>Inflation %</label><input type="number" class="g-inf" min="0" max="20" step="0.5" value="${esc(inflation)}" required /></div>
      <button type="button" class="btn btn-secondary btn-sm g-remove" aria-label="Remove goal">✕</button>
    `;
    row.querySelector(".g-remove").addEventListener("click", () => {
      if (goalsRowsEl.children.length > 1) row.remove();
    });
    goalsRowsEl.appendChild(row);
  }
  addGoalRow("Annual Travel & Holidays", 120000, 1, 6.5);
  addGoalRow("Jewellery Milestone", 500000, 3, 8.5);
  document.getElementById("btn-add-goal").addEventListener("click", () => {
    if (goalsRowsEl.children.length < 8) addGoalRow("Custom Goal", 150000, 2, 6.0);
  });

  function clearFormErrors(form) {
    form.querySelectorAll(".field-error").forEach((el) => (el.textContent = ""));
    const alertBox = form.querySelector(".form-alert");
    if (alertBox) {
      alertBox.classList.add("hidden");
      alertBox.textContent = "";
    }
  }

  function showFormErrors(form, err) {
    const alertBox = form.querySelector(".form-alert");
    if (alertBox) {
      alertBox.textContent = err.message || "Please check your inputs.";
      alertBox.classList.remove("hidden");
    }
    if (err.fieldErrors) {
      Object.entries(err.fieldErrors).forEach(([field, msg]) => {
        const span = form.querySelector(`[data-err="${field}"]`);
        if (span) span.textContent = msg;
      });
    }
  }

  function setLoading(isLoading) {
    if (isLoading) loadingPill.classList.remove("hidden");
    else loadingPill.classList.add("hidden");
    document.getElementById("btn-lump-submit").disabled = isLoading;
    document.getElementById("btn-goals-submit").disabled = isLoading;
    document.getElementById("btn-nl-submit").disabled = isLoading;
  }

  let lastPlanRequest = null;

  function renderStrategy(strategy) {
    resultsEmpty.classList.add("hidden");
    resultsContent.classList.remove("hidden");
    const narrative = strategy.narrative || { bullets: [], learned_profile_applied: "" };
    const guard = strategy.guardrails || { dicgc_warnings: [], tds_warnings: [] };
    const guide = strategy.action_guide;

    let bodyHtml = "";
    if (guide && Array.isArray(guide.steps)) {
      bodyHtml += `
        <div class="action-guide-box">
          <h3>${esc(guide.title)}</h3>
          <p>${esc(guide.intro)}</p>
          <ol class="action-steps">${guide.steps.map((st) => `<li>${esc(st)}</li>`).join("")}</ol>
        </div>
      `;
    }

    bodyHtml += `
      <div class="info-box">
        <strong>${esc(narrative.headline || "AI Strategy Rationale")}</strong><br/>
        <span class="muted">Applied Profile: ${esc(narrative.learned_profile_applied)}</span>
        <ul>${(narrative.bullets || []).map((b) => `<li>${esc(b)}</li>`).join("")}</ul>
      </div>
    `;

    if (strategy.mode === "lump_sum") {
      const s = strategy.summary;
      const feas = strategy.feasibility;
      const lumpDonut = buildDonutSvg(
        "Bank Allocation Split",
        strategy.instruments.map((i) => ({ label: i.bank_name, value: i.principal_inr }))
      );
      const dicgcMeters = buildDicgcMetersHtml(
        strategy.instruments.map((i) => ({ label: i.bank_name, value: i.principal_inr }))
      );
      bodyHtml += `
        <div class="kpi-grid">
          <div class="kpi"><span>${esc(t("kpi_rate"))}</span><strong>${Number(s.weighted_avg_rate_pct).toFixed(2)}% p.a.</strong></div>
          <div class="kpi"><span>${esc(t("kpi_monthly"))}</span><strong>${formatINR(s.monthly_net_income_inr)}/mo</strong></div>
          <div class="kpi"><span>${esc(t("kpi_maturity"))}</span><strong>${formatINR(s.total_projected_maturity_inr)}</strong></div>
        </div>
        <div class="bento-viz-grid">${lumpDonut}${dicgcMeters}</div>
        <div class="${feas.feasible_without_principal_drawdown ? "banner-ok" : "banner-warn"}">
          ${esc(feas.message)}
        </div>
        <h3>${esc(t("deposit_split_h"))}</h3>
        <div class="split-cards">
          ${strategy.instruments
            .map(
              (i, idx) => `<div class="split-card">
                <div class="split-card-top">
                  <div>
                    <strong>${esc(i.slot)} — ${esc(i.bank_name)} (${esc(i.tier)})</strong><br/>
                    <span class="muted">${esc(i.payout_mode)} • ${esc(i.tenure_label)} @ ${Number(i.rate_pct).toFixed(2)}% p.a.</span>
                  </div>
                  <div class="split-card-metrics">
                    <strong>${formatINR(i.principal_inr)}</strong><br/>
                    <span class="muted">${i.monthly_net_income_inr > 0 ? formatINR(i.monthly_net_income_inr) + "/mo net" : "Maturity: " + formatINR(i.projected_maturity_inr)}</span>
                  </div>
                </div>
                <div class="dep-actions">
                  <button type="button" class="btn btn-secondary btn-sm btn-track-deposit" data-track-kind="fd" data-track-idx="${idx}">✓ Booked — Track in My Deposits</button>
                </div>
                ${i.execution_steps && i.execution_steps.length
                  ? `<details class="exec-details">
                      <summary>${esc(t("expand_steps"))}</summary>
                      <ul class="exec-steps-list">${i.execution_steps.map((st) => `<li>${esc(st)}</li>`).join("")}</ul>
                    </details>`
                  : ""}
              </div>`
            )
            .join("")}
        </div>
      `;
      if (strategy.rd_sweep) {
        const rd = strategy.rd_sweep;
        bodyHtml += `<div class="banner-ok"><strong>RD Sweep Suggestion:</strong> Auto-sweep ${formatINR(rd.monthly_installment_inr)}/mo into a 1Y RD at ${esc(rd.bank_name)} (${Number(rd.rate_pct).toFixed(2)}%) → ${formatINR(rd.net_maturity_inr)} net maturity.</div>`;
      }
    } else {
      const s = strategy.summary;
      const maxCap = Math.max(...strategy.yearly_projection.map((y) => y.monthly_savings_capacity_inr), 1);
      const allBuckets = strategy.surplus_allocation
        ? [...strategy.goal_allocations, strategy.surplus_allocation]
        : strategy.goal_allocations;
      const goalDonut = buildDonutSvg(
        "Monthly Savings Deployment",
        allBuckets.map((g) => ({ label: g.goal_name, value: g.monthly_rd_required_inr }))
      );
      bodyHtml += `
        <div class="kpi-grid">
          <div class="kpi"><span>${esc(t("kpi_goal_rds"))}</span><strong>${formatINR(s.total_monthly_goal_rd_inr)}/mo</strong></div>
          <div class="kpi"><span>${esc(t("kpi_y1_surplus"))}</span><strong>${s.feasible_year_1 ? "+" + formatINR(s.year1_surplus_inr) + "/mo" : "-" + formatINR(s.year1_shortfall_inr) + "/mo"}</strong></div>
          <div class="kpi"><span>${esc(t("kpi_total_deployed"))}</span><strong>${formatINR(s.total_allocated_monthly_inr ?? s.total_monthly_goal_rd_inr)}/mo</strong></div>
        </div>
        ${goalDonut ? `<div class="bento-viz-grid">${goalDonut}</div>` : ""}
        <div class="${s.feasible_year_1 ? "banner-ok" : "banner-warn"}">
          ${s.feasible_year_1
            ? `100% of ${formatINR(s.year1_monthly_savings_inr)}/mo deployed: ${formatINR(s.total_monthly_goal_rd_inr)}/mo into Goal RDs + ${formatINR(s.year1_surplus_inr)}/mo into Surplus Wealth RD (5-Yr surplus wealth ~${formatINR(s.projected_5yr_surplus_corpus_inr)}).`
            : `Year-1 Shortfall of ${formatINR(s.year1_shortfall_inr)}/mo detected. ${(strategy.rescue_options || []).map(esc).join(" ")}`}
        </div>
        <h3>${esc(t("goal_alloc_h"))}</h3>
        <div class="split-cards">
          ${allBuckets
            .map(
              (g, idx) => `<div class="split-card">
                <div class="split-card-top">
                  <div>
                    <strong>${esc(g.goal_name)} (Every ${g.cadence_years}Y)</strong><br/>
                    <span class="muted">${esc(g.bank_name)} (${Number(g.rd_rate_pct).toFixed(2)}% p.a.) • ${esc(g.liquidity_tip)}</span>
                  </div>
                  <div class="split-card-metrics">
                    <strong>${formatINR(g.monthly_rd_required_inr)}/mo</strong><br/>
                    <span class="muted">${g.goal_name.includes("Surplus") ? "1Y Net Maturity: " + formatINR(g.projected_net_maturity_inr) : "Target: " + formatINR(g.future_target_inr) + " (Today: " + formatINR(g.today_target_inr) + ")"}</span>
                  </div>
                </div>
                <div class="dep-actions">
                  <button type="button" class="btn btn-secondary btn-sm btn-track-deposit" data-track-kind="rd" data-track-idx="${idx}">✓ Booked — Track in My Deposits</button>
                </div>
                ${g.execution_steps && g.execution_steps.length
                  ? `<details class="exec-details">
                      <summary>${esc(t("expand_steps"))}</summary>
                      <ul class="exec-steps-list">${g.execution_steps.map((st) => `<li>${esc(st)}</li>`).join("")}</ul>
                    </details>`
                  : ""}
              </div>`
            )
            .join("")}
        </div>
        <h3>${esc(t("traj_h"))}</h3>
        <div class="bar-chart">
          ${strategy.yearly_projection
            .map((y) => {
              const pct = Math.round((y.monthly_savings_capacity_inr / maxCap) * 100);
              const due = y.goals_maturing.length ? ` • Maturing: ${y.goals_maturing.join(", ")}` : "";
              return `<div class="bar-row">
                <span>Year ${y.year}</span>
                <progress class="bar-progress" value="${pct}" max="100" aria-label="Year ${y.year} savings capacity"></progress>
                <span>${formatINR(y.monthly_savings_capacity_inr)}/mo</span>
              </div><div class="bar-sub">Surplus/Gap: ${formatINR(y.monthly_surplus_or_deficit_inr)}/mo${esc(due)}</div>`;
            })
            .join("")}
        </div>
      `;
    }

    // DICGC & Section 194A TDS Guardrails
    const warnings = [...(guard.dicgc_warnings || []), ...(guard.tds_warnings || [])];
    bodyHtml += `
      <div class="${warnings.length ? "banner-warn" : "banner-ok"}">
        <strong>${esc(t("guardrails_h"))}:</strong>
        ${warnings.length ? warnings.map((w) => `<div>• ${esc(w)}</div>`).join("") : esc(t("guardrails_ok"))}
        <div class="muted policy-note">${esc(strategy.policy.tds_note)}</div>
      </div>
    `;

    // Inline Feedback Widget
    bodyHtml += `
      <div class="feedback-box">
        <strong>${esc(t("fb_prompt"))}</strong>
        <div class="feedback-actions">
          <button type="button" class="btn btn-primary btn-sm fb-quick" data-rating="helpful" data-tag="accurate">${esc(t("fb_helpful"))}</button>
          <button type="button" class="btn btn-secondary btn-sm fb-quick" data-rating="adjust" data-tag="prefer_psu">${esc(t("fb_psu"))}</button>
          <button type="button" class="btn btn-secondary btn-sm fb-quick" data-rating="adjust" data-tag="higher_liquidity">${esc(t("fb_liquid"))}</button>
          <button type="button" class="btn btn-secondary btn-sm fb-quick" data-rating="adjust" data-tag="higher_yield">${esc(t("fb_yield"))}</button>
        </div>
        <div class="nl-row">
          <input id="fb-comment" type="text" maxlength="280" placeholder="${esc(t("fb_placeholder"))}" />
          <button id="btn-fb-submit" type="button" class="btn btn-secondary btn-sm">${esc(t("btn_send_fb"))}</button>
        </div>
        <div id="fb-status" class="muted fb-status-msg"></div>
      </div>
    `;

    resultsContent.innerHTML = bodyHtml;

    // Phase 2: 1-Click "Booked -> Track in My Deposits"
    resultsContent.querySelectorAll(".btn-track-deposit").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const kind = btn.dataset.trackKind;
        const idx = Number(btn.dataset.trackIdx);
        const startDt = new Date();
        const startIso = startDt.toISOString().slice(0, 10);
        let payload = null;
        if (kind === "fd" && strategy.instruments && strategy.instruments[idx]) {
          const item = strategy.instruments[idx];
          const matDt = new Date(startDt);
          matDt.setMonth(matDt.getMonth() + Number(item.tenure_months || 12));
          payload = {
            holder_name: "Self",
            holder_is_senior: Boolean(strategy.summary && strategy.summary.senior_citizen),
            bank_id: item.bank_id,
            deposit_type: "FD",
            principal_or_monthly_inr: Number(item.principal_inr),
            interest_rate_pct: Number(item.rate_pct),
            start_date: startIso,
            maturity_date: matDt.toISOString().slice(0, 10),
            auto_renew: false,
            notes: `Planner ${item.slot}`,
          };
        } else if (kind === "rd") {
          const buckets = strategy.surplus_allocation
            ? [...(strategy.goal_allocations || []), strategy.surplus_allocation]
            : (strategy.goal_allocations || []);
          const item = buckets[idx];
          if (item) {
            const matDt = new Date(startDt);
            matDt.setMonth(matDt.getMonth() + Number(item.cadence_years || 1) * 12);
            payload = {
              holder_name: "Self",
              holder_is_senior: false,
              bank_id: item.bank_id,
              deposit_type: "RD",
              principal_or_monthly_inr: Number(item.monthly_rd_required_inr),
              interest_rate_pct: Number(item.rd_rate_pct),
              start_date: startIso,
              maturity_date: matDt.toISOString().slice(0, 10),
              auto_renew: false,
              notes: `Goal: ${item.goal_name}`,
            };
          }
        }
        if (!payload) return;
        await withButtonBusy(btn, t("busy_saving"), async () => {
          await apiFetch("/api/portfolio", { method: "POST", body: JSON.stringify(payload) });
          btn.textContent = "Tracked in My Deposits ✓";
          btn.disabled = true;
          showToast("Saved to My Deposits ✓");
        });
      });
    });

    // Bind Feedback handlers
    const fbStatus = document.getElementById("fb-status");
    async function sendFeedback(rating, tag, goThankYou = false) {
      const comment = (document.getElementById("fb-comment") || {}).value || "";
      const res = await apiFetch("/api/feedback", {
        method: "POST",
        body: JSON.stringify({
          strategy_id: strategy.strategy_id,
          widget_area: "strategy_card",
          rating,
          reason_tag: tag,
          comment,
        }),
      });
      fbStatus.innerHTML = `<strong>AI Learned:</strong> ${esc((res.learning.learned_actions || []).join(" "))}`;
      refreshSessionState(true).catch(() => {});
      if (goThankYou) {
        window.location.href = "/thank-you?reason=feedback";
      }
    }

    resultsContent.querySelectorAll(".fb-quick").forEach((btn) => {
      btn.addEventListener("click", () => sendFeedback(btn.dataset.rating, btn.dataset.tag, false));
    });
    const btnFb = document.getElementById("btn-fb-submit");
    if (btnFb) {
      btnFb.addEventListener("click", () => sendFeedback("adjust", "custom_note", true));
    }
  }

  function formatHistoryItemHtml(h) {
    const label = h.mode === "lump_sum"
      ? `Lump Sum ${formatINR(h.input_payload.corpus_inr)}`
      : `Monthly ${formatINR(h.input_payload.monthly_savings_inr)}/mo (${(h.input_payload.goals || []).length} goals)`;
    return `<li><strong>${esc(label)}</strong> ${h.prompt_text ? `— "${esc(h.prompt_text)}"` : ""} <span class="muted">(${esc(h.policy_stance)})</span></li>`;
  }

  function prependHistoryItem(h) {
    const histList = document.getElementById("session-history-list");
    if (!histList || !h) return;
    if (histList.querySelector("li.muted")) histList.replaceChildren();
    histList.insertAdjacentHTML("afterbegin", formatHistoryItemHtml(h));
    while (histList.children.length > 8) {
      histList.removeChild(histList.lastElementChild);
    }
  }

  let idleWarnTimer = null;
  let idleLogoutTimer = null;
  let idleListenersBound = false;
  function resetIdleTimers(timeoutSec) {
    if (idleWarnTimer) clearTimeout(idleWarnTimer);
    if (idleLogoutTimer) clearTimeout(idleLogoutTimer);
    if (!timeoutSec) return;
    const ms = Math.max(60, Number(timeoutSec)) * 1000;
    if (ms > 65000) {
      idleWarnTimer = setTimeout(() => {
        showToast("Session idle — signing out in 60s");
      }, ms - 60000);
    }
    idleLogoutTimer = setTimeout(async () => {
      try {
        await apiFetch("/api/auth/logout", { method: "POST", body: JSON.stringify({}) });
      } catch (_) {}
      window.location.href = "/account";
    }, ms);
  }

  async function refreshSessionState(forceRefresh = false) {
    const data = await getSessionSnapshot(forceRefresh);
    const isLoggedIn = Boolean(data.current_user);
    if (isLoggedIn) {
      const idleSec = Number(data.idle_timeout_seconds || 900);
      resetIdleTimers(idleSec);
      if (!idleListenersBound) {
        idleListenersBound = true;
        ["mousemove", "keydown", "click", "touchstart"].forEach((evt) => {
          document.addEventListener(evt, () => resetIdleTimers(idleSec), { passive: true });
        });
      }
    } else {
      resetIdleTimers(0);
    }
    const mfaPanel = document.getElementById("mfa-settings-panel");
    if (mfaPanel) {
      mfaPanel.classList.toggle("hidden", !isLoggedIn);
      const mfaOn = Boolean(data.current_user && data.current_user.mfa_enabled);
      const btnSetup = document.getElementById("btn-mfa-setup");
      const btnDisable = document.getElementById("btn-mfa-disable");
      const mfaStatusText = document.getElementById("mfa-status-text");
      if (btnSetup) btnSetup.classList.toggle("hidden", mfaOn);
      if (btnDisable) btnDisable.classList.toggle("hidden", !mfaOn);
      if (mfaStatusText) {
        mfaStatusText.textContent = mfaOn
          ? `TOTP MFA is ENABLED (Platform policy: ${data.mfa_policy || "off"}).`
          : `TOTP MFA is not enabled yet (Platform policy: ${data.mfa_policy || "off"}).`;
      }
    }
    const superMfaSelect = document.getElementById("superadmin-mfa-policy");
    if (superMfaSelect && data.mfa_policy) superMfaSelect.value = data.mfa_policy;
    const isSuper = Boolean(data.current_user && data.current_user.role === "superadmin");
    const hasByok = isLoggedIn && Boolean(sessionStorage.getItem("vs_byok_gemini_key"));
    if (byokBox) byokBox.classList.toggle("hidden", !isLoggedIn || isSuper);
    if (copilotLiveSearch) {
      copilotLiveSearch.dataset.super = isSuper ? "1" : "0";
      copilotLiveSearch.disabled = !(isSuper || hasByok);
      if (copilotLiveSearch.disabled) copilotLiveSearch.checked = false;
    }
    const eqLiveCb = document.getElementById("equity-live-search");
    if (eqLiveCb) {
      eqLiveCb.disabled = !isSuper;
      if (!isSuper) eqLiveCb.checked = false;
    }
    const profBox = document.getElementById("learned-profile-box");
    const histList = document.getElementById("session-history-list");
    const alertsBox = document.getElementById("active-alerts-box");
    const alertStrip = document.getElementById("alert-banner-area");

    if (profBox && data.preferences) {
      const userLine = data.current_user
        ? `<div class="pill">Signed in: ${esc(data.current_user.display_name)} (${esc(data.current_user.role)})</div><br/>`
        : `<div class="muted">Guest mode (<a href="/account">Sign in / Switch Role</a>)</div>`;
      profBox.innerHTML = `
        ${userLine}
        <strong>Learned Preference Profile:</strong><br/>
        <span>${esc(data.preferences.notes_summary)}</span><br/>
        <span class="muted">Community feedback signals logged: ${data.global_feedback_stats.total_feedback}</span>
      `;
      if (data.current_user && (data.current_user.is_senior || data.current_user.role === "SENIOR")) {
        const ls = document.getElementById("lump_senior");
        const gs = document.getElementById("goals_senior");
        if (ls) ls.checked = true;
        if (gs) gs.checked = true;
      }
    }
    if (histList) {
      if (!data.history || !data.history.length) {
        histList.innerHTML = `<li class="muted">No saved requests yet in this session.</li>`;
      } else {
        histList.innerHTML = data.history.map(formatHistoryItemHtml).join("");
      }
    }
    if (alertsBox) {
      alertsBox.innerHTML = (data.alerts || [])
        .map(
          (a) => `<div class="alert-item ${a.status === "TRIGGERED" ? "triggered" : ""}">
            <strong>${esc(a.bank_name)}</strong> (${a.direction === "ABOVE_OR_EQUAL" ? "≥" : "≤"} ${Number(a.target_rate).toFixed(2)}%) —
            <span>${esc(a.status)}</span>
            ${a.triggered_message ? `<div>${esc(a.triggered_message)}</div>` : ""}
          </div>`
        )
        .join("");
    }
    const triggered = (data.alerts || []).filter((a) => a.status === "TRIGGERED");
    const matAlerts = data.maturity_alerts || [];
    if (alertStrip) {
      const lines = [];
      if (triggered.length) {
        lines.push(`🔔 <strong>Rate Alert Triggered:</strong> ${triggered.map((t) => esc(t.triggered_message)).join(" | ")}`);
      }
      if (matAlerts.length) {
        lines.push(`📅 <strong>Deposit Maturity Notice (${matAlerts.length}):</strong> ${matAlerts.slice(0, 2).map((m) => esc(m.message)).join(" | ")} <a href="/portfolio">Open Reinvestment Playbook →</a>`);
      }
      if (lines.length) {
        alertStrip.classList.remove("hidden");
        alertStrip.innerHTML = lines.join("<br/>");
      } else {
        alertStrip.classList.add("hidden");
      }
    }
  }

  // Submit Mode A
  lumpForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearFormErrors(lumpForm);
    setLoading(true);
    try {
      const tiers = Array.from(lumpForm.querySelectorAll('input[name="lump_tiers"]:checked')).map((el) => el.value);
      const selectedBanks = Array.from(lumpForm.querySelectorAll('input[name="lump_banks"]:checked')).map((el) => el.value);
      const payload = {
        corpus_inr: Number(document.getElementById("corpus_inr").value),
        expected_monthly_income_inr: lumpPurpose === "growth" ? 0 : Number(document.getElementById("expected_monthly_income_inr").value || 0),
        horizon_months: Number(document.getElementById("horizon_months").value),
        tax_slab_pct: Number(document.getElementById("lump_tax_slab").value),
        policy_stance: document.getElementById("lump_policy").value,
        senior_citizen: document.getElementById("lump_senior").checked,
        reinvest_interest: document.getElementById("lump_reinvest").checked,
        allowed_bank_tiers: tiers,
        selected_banks: selectedBanks,
        lang: i18n.getLang(),
      };
      lastPlanRequest = { endpoint: "/api/plan/lump-sum", payload };
      const res = await apiFetch("/api/plan/lump-sum", { method: "POST", body: JSON.stringify(payload) });
      renderStrategy(res.strategy);
      if (res.history_item) prependHistoryItem(res.history_item);
      else refreshSessionState(true).catch(() => {});
      trackEvent("plan_lump_sum");
    } catch (err) {
      showFormErrors(lumpForm, err);
    } finally {
      setLoading(false);
    }
  });

  // Submit Mode B
  goalsForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearFormErrors(goalsForm);
    setLoading(true);
    try {
      const tiers = Array.from(goalsForm.querySelectorAll('input[name="goals_tiers"]:checked')).map((el) => el.value);
      const selectedBanks = Array.from(goalsForm.querySelectorAll('input[name="goals_banks"]:checked')).map((el) => el.value);
      const goals = Array.from(goalsRowsEl.querySelectorAll(".goal-row")).map((row) => ({
        name: row.querySelector(".g-name").value,
        target_amount_inr: Number(row.querySelector(".g-target").value),
        cadence_years: Number(row.querySelector(".g-cadence").value),
        inflation_pct: Number(row.querySelector(".g-inf").value),
      }));
      const payload = {
        monthly_savings_inr: Number(document.getElementById("monthly_savings_inr").value),
        annual_step_up_pct: Number(document.getElementById("annual_step_up_pct").value),
        tax_slab_pct: Number(document.getElementById("goals_tax_slab").value),
        policy_stance: document.getElementById("goals_policy").value,
        adjust_inflation: document.getElementById("goals_inflation").checked,
        senior_citizen: document.getElementById("goals_senior").checked,
        allowed_bank_tiers: tiers,
        selected_banks: selectedBanks,
        lang: i18n.getLang(),
        goals,
      };
      lastPlanRequest = { endpoint: "/api/plan/monthly-goals", payload };
      const res = await apiFetch("/api/plan/monthly-goals", { method: "POST", body: JSON.stringify(payload) });
      renderStrategy(res.strategy);
      if (res.history_item) prependHistoryItem(res.history_item);
      else refreshSessionState(true).catch(() => {});
      trackEvent("plan_monthly_goals");
    } catch (err) {
      showFormErrors(goalsForm, err);
    } finally {
      setLoading(false);
    }
  });

  // Natural Language Submit + Presets
  const nlForm = document.getElementById("nl-form");
  const nlPrompt = document.getElementById("nl-prompt");
  const nlError = document.getElementById("nl-error");
  const nlCharCount = document.getElementById("nl-char-count");
  if (nlPrompt && nlCharCount) {
    nlPrompt.addEventListener("input", () => {
      nlCharCount.textContent = `${nlPrompt.value.length} / 350 chars`;
    });
    nlPrompt.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
        e.preventDefault();
        runNaturalPrompt(nlPrompt.value);
      }
    });
  }

  function syncFormFromParsed(mode, input) {
    if (!input) return;
    if (mode === "lump_sum") {
      if (corpusInput) corpusInput.value = input.corpus_inr;
      const incVal = Number(input.expected_monthly_income_inr || 0);
      if (incomeInput) incomeInput.value = incVal;
      setLumpPurpose(incVal > 0 ? "income" : "growth");
      if (horizonInput) horizonInput.value = input.horizon_months || 36;
      document.getElementById("lump_tax_slab").value = String(input.tax_slab_pct ?? 20);
      document.getElementById("lump_senior").checked = Boolean(input.senior_citizen);
      document.getElementById("lump_reinvest").checked = Boolean(input.reinvest_interest);
      updateLumpHints();
    } else if (mode === "monthly_goals") {
      document.getElementById("monthly_savings_inr").value = input.monthly_savings_inr;
      document.getElementById("annual_step_up_pct").value = input.annual_step_up_pct;
      document.getElementById("goals_tax_slab").value = String(input.tax_slab_pct ?? 20);
      document.getElementById("goals_senior").checked = Boolean(input.senior_citizen);
      if (Array.isArray(input.goals) && input.goals.length) {
        goalsRowsEl.replaceChildren();
        input.goals.forEach((g) => addGoalRow(g.name, g.target_amount_inr, g.cadence_years, g.inflation_pct));
      }
    }
  }

  async function runNaturalPrompt(text) {
    nlError.textContent = "";
    setLoading(true);
    try {
      const activeBanks = Array.from(
        document.querySelectorAll('input[name="lump_banks"]:checked, input[name="goals_banks"]:checked')
      ).map((el) => el.value);
      const uniqueBanks = [...new Set(activeBanks)];
      const payload = { prompt: text, selected_banks: uniqueBanks, lang: i18n.getLang() };
      lastPlanRequest = { endpoint: "/api/plan/natural", payload };
      const res = await apiFetch("/api/plan/natural", { method: "POST", body: JSON.stringify(payload) });
      switchMode(res.parsed_mode);
      syncFormFromParsed(res.parsed_mode, res.parsed_input);
      renderStrategy(res.strategy);
      if (res.history_item) prependHistoryItem(res.history_item);
      else refreshSessionState(true).catch(() => {});
      trackEvent("plan_natural_language", { mode: res.parsed_mode });
    } catch (err) {
      nlError.textContent = err.message || "Enter a valid prompt.";
    } finally {
      setLoading(false);
    }
  }

  let langPlanAbortCtrl = null;
  let langPlanSeq = 0;

  window.addEventListener("vs:lang-changed", async (ev) => {
    if (!lastPlanRequest) return;
    if (langPlanAbortCtrl) langPlanAbortCtrl.abort();
    langPlanAbortCtrl = new AbortController();
    const mySeq = ++langPlanSeq;
    lastPlanRequest.payload.lang = ev.detail.lang;
    setLoading(true);
    try {
      const res = await apiFetch(lastPlanRequest.endpoint, {
        method: "POST",
        body: JSON.stringify(lastPlanRequest.payload),
        signal: langPlanAbortCtrl.signal,
      });
      if (mySeq !== langPlanSeq) return;
      renderStrategy(res.strategy);
    } catch (err) {
      if (err && err.name === "AbortError") return;
    } finally {
      if (mySeq === langPlanSeq) setLoading(false);
    }
  });

  nlForm.addEventListener("submit", (e) => {
    e.preventDefault();
    runNaturalPrompt(nlPrompt.value);
  });

  document.querySelectorAll(".chip[data-preset], .chip-trigger[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = btn.dataset.preset;
      const samples = {
        lump: "I have 10 lakh and need constant monthly income of 5500 with safe FDs",
        goals: "I can save 35000 per month with 10% increment to buy jewellery every 3 years worth 5 lakh and travel every 1 year budget 1.2 lakh",
        senior: "Senior citizen with 15 lakh looking for regular monthly income in PSU banks",
      };
      nlPrompt.value = samples[p] || samples.lump;
      runNaturalPrompt(nlPrompt.value);
      const ws = document.getElementById("planner-workspace");
      if (ws && btn.classList.contains("chip-trigger")) {
        ws.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  });

  // Quick Rate Alert
  const alertForm = document.getElementById("quick-alert-form");
  const alertErr = document.getElementById("alert-form-error");
  alertForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    alertErr.textContent = "";
    try {
      await apiFetch("/api/alerts", {
        method: "POST",
        body: JSON.stringify({
          bank_id: document.getElementById("alert_bank_id").value,
          direction: document.getElementById("alert_direction").value,
          target_rate: Number(document.getElementById("alert_target_rate").value),
        }),
      });
      window.location.href = "/thank-you?reason=alert";
    } catch (err) {
      alertErr.textContent = err.message || "Invalid alert parameters.";
    }
  });

  // Reset Session (DPDP)
  document.getElementById("btn-reset-session").addEventListener("click", async () => {
    await apiFetch("/api/session/reset", { method: "POST", body: "{}" });
    resultsContent.classList.add("hidden");
    resultsEmpty.classList.remove("hidden");
    await refreshSessionState(true);
  });

  refreshSessionState();
  const sweepAmt = Number(new URLSearchParams(window.location.search).get("sweep") || 0);
  if (sweepAmt >= 5000 && corpusInput) {
    corpusInput.value = String(sweepAmt);
    setLumpPurpose("growth");
    switchMode("lump_sum");
    lumpForm.dispatchEvent(new Event("submit", { cancelable: true }));
    showToast(`Pre-filled ${formatINR(sweepAmt)} profit-sweep FD plan ✓`);
  }
})();
