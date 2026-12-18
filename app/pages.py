"""Server-rendered HTML page shells with full SEO, Open Graph, DPDP cookie banner, and 404 support."""

from __future__ import annotations

from app.config import APP_NAME, CONTACT_ADDRESS, CONTACT_EMAIL, GRIEVANCE_OFFICER
from app.rates_policy import SUPPORTED_BANKS
from app.security import escape_html


def _bank_checkboxes_html(input_name: str) -> str:
    return "\n".join(
        f'                  <label class="bank-chip"><input type="checkbox" name="{input_name}" value="{escape_html(b["bank_id"])}" /> {escape_html(b["short_name"])}</label>'
        for b in SUPPORTED_BANKS
    )


def _bank_options_html(use_short: bool = False) -> str:
    key = "short_name" if use_short else "bank_name"
    return "\n".join(
        f'              <option value="{escape_html(b["bank_id"])}">{escape_html(b[key])}</option>'
        for b in SUPPORTED_BANKS
    )

PAGE_META: dict[str, dict[str, str]] = {
    "/": {
        "title": f"{APP_NAME} — Indian FD, RD & Equity AI Wealth Planner",
        "description": "Plan Indian Fixed Deposits & Recurring Deposits in real time. Optimize monthly income, multi-year jewellery & travel step-up goals, RBI policy timing, TDS, and DICGC safety.",
    },
    "/portfolio": {
        "title": f"My Existing FDs, RDs & Maturity Alerts | {APP_NAME}",
        "description": "Track your existing Indian bank FDs and RDs, receive 5-day and 1-month maturity alerts, check per-holder ₹5L DICGC safety, and get AI reinvestment strategies.",
    },
    "/rates": {
        "title": f"Indian Bank FD & RD Interest Rates & Alerts | {APP_NAME}",
        "description": "Compare PSU, Private, and Small Finance Bank FD/RD interest rates across India, simulate RBI rate shifts, and set instant rate-change alerts.",
    },
    "/account": {
        "title": f"Account, Family Roles & Access Control | {APP_NAME}",
        "description": "Sign in or register for VaultStep with Saver, Senior Citizen (60+), or Rate Admin roles to sync your existing FD/RD portfolio across sessions.",
    },
    "/privacy": {
        "title": f"Privacy Policy (DPDP Act 2023) | {APP_NAME}",
        "description": "How VaultStep handles session cookies, zero-PII financial simulations, and user data erasure under India's Digital Personal Data Protection Act 2023.",
    },
    "/terms": {
        "title": f"Terms, Conditions & Regulatory Disclosures | {APP_NAME}",
        "description": "Educational simulator terms, DICGC ₹5 lakh deposit insurance notes, Section 194A TDS rules, and non-advisory disclosures for Indian depositors.",
    },
    "/thank-you": {
        "title": f"Thank You — Submission Recorded | {APP_NAME}",
        "description": "Thank you for your feedback or rate-alert subscription on VaultStep. Your preferences help personalize future FD/RD strategies.",
    },
    "/404": {
        "title": f"404 — Page Not Found | {APP_NAME}",
        "description": "The page you requested could not be found on VaultStep. Return to the FD & RD Investment Planner or Bank Rate Matrix.",
    },
}


def _layout(path: str, csrf_token: str, body_html: str) -> str:
    meta = PAGE_META.get(path, PAGE_META["/404"])
    title = escape_html(meta["title"])
    desc = escape_html(meta["description"])
    canonical_path = path if path != "/404" else "/"

    return f"""<!DOCTYPE html>
<html lang="en-IN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="color-scheme" content="light dark" />
  <meta name="csrf-token" content="{escape_html(csrf_token)}" />
  <title>{title}</title>
  <meta name="description" content="{desc}" />
  <meta property="og:type" content="website" />
  <meta property="og:title" content="{title}" />
  <meta property="og:description" content="{desc}" />
  <meta property="og:image" content="/og-image.png" />
  <meta property="og:url" content="{escape_html(canonical_path)}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{title}" />
  <meta name="twitter:description" content="{desc}" />
  <meta name="twitter:image" content="/og-image.png" />
  <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
  <link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png" />
  <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />
  <link rel="stylesheet" href="/static/styles.css?v=15" />
</head>
<body data-page="{escape_html(path)}">
  <div id="top-load-bar" class="top-load-bar{' is-active' if path in ('/', '/portfolio', '/rates', '/account') else ''}" role="progressbar" aria-label="Loading page content" aria-hidden="true"></div>
  <a class="skip-link" href="#main-content">Skip to main content</a>
  <header class="site-header">
    <div class="top-identity-bar">
      <div class="container top-identity-inner">
        <div id="global-user-bar" class="global-user-bar">
          <span class="user-dot guest" aria-hidden="true"></span>
          <span><span data-i18n="guest_mode">Guest Mode</span> · <a href="/account" data-i18n="signin_register">Sign In / Register</a></span>
        </div>
        <button id="global-logout-btn" type="button" class="btn-topbar hidden" data-i18n="btn_sign_out">Sign Out</button>
      </div>
    </div>
    <div class="container header-inner">
      <a class="brand" href="/">
        <img src="/favicon-32x32.png" alt="VaultStep emblem showing ascending deposit steps" width="32" height="32" />
        <div>
          <span class="brand-name">{APP_NAME}</span>
          <span class="brand-sub" data-i18n="brand_sub">India FD, RD &amp; Equity AI</span>
        </div>
      </a>
      <nav class="main-nav" aria-label="Primary navigation">
        <a href="/" data-i18n="nav_planner" class="{'active' if path == '/' else ''}">Planner</a>
        <a href="/portfolio" data-i18n="nav_portfolio" class="{'active' if path == '/portfolio' else ''}">Portfolio (FD/RD &amp; Equity)</a>
        <a href="/rates" data-i18n="nav_rates" class="{'active' if path == '/rates' else ''}">Bank Rates</a>
        <a href="/account" data-i18n="nav_account" class="{'active' if path == '/account' else ''}">Account</a>
        <a href="/privacy" data-i18n="nav_privacy" class="{'active' if path == '/privacy' else ''}">Privacy</a>
        <a href="/terms" data-i18n="nav_terms" class="{'active' if path == '/terms' else ''}">Terms</a>
      </nav>
      <div class="lang-switch" role="group" aria-label="Language selector">
        <button type="button" class="lang-btn active" data-lang="en">English</button>
        <button type="button" class="lang-btn" data-lang="hi">हिन्दी</button>
        <button type="button" class="lang-btn" data-lang="kn">ಕನ್ನಡ</button>
        <button id="theme-toggle-btn" type="button" class="theme-toggle-btn" aria-label="Toggle dark or light theme">🌙</button>
      </div>
    </div>
  </header>

  <main id="main-content" class="container">
    {body_html}
  </main>

  <footer class="site-footer">
    <div class="container footer-grid">
      <div>
        <div class="footer-brand">
          <img src="/favicon-32x32.png" alt="VaultStep brand icon" width="24" height="24" />
          <strong>{APP_NAME}</strong>
        </div>
        <p class="muted" data-i18n="footer_desc">
          Deterministic Indian bank FD/RD math paired with RBI policy timing, Section 194A TDS awareness,
          and ₹5,00,000 DICGC per-bank safety checks.
        </p>
      </div>
      <div>
        <h3 data-i18n="footer_h1">Platform &amp; Compliance</h3>
        <ul class="footer-links">
          <li><a href="/" data-i18n="nav_planner">Dual-Mode Strategy Planner</a></li>
          <li><a href="/portfolio" data-i18n="nav_portfolio">Existing FD/RD Tracker &amp; Maturity Alerts</a></li>
          <li><a href="/rates" data-i18n="nav_rates">Live Bank Rate Matrix &amp; Alerts</a></li>
          <li><a href="/account" data-i18n="nav_account">Account &amp; Role Management</a></li>
          <li><a href="/privacy" data-i18n="nav_privacy">Privacy Policy (DPDP Act 2023)</a></li>
          <li><a href="/terms" data-i18n="nav_terms">Terms &amp; Educational Disclaimer</a></li>
        </ul>
      </div>
      <div>
        <h3 data-i18n="footer_h2">Contact &amp; Grievance</h3>
        <p class="muted">{escape_html(CONTACT_ADDRESS)}</p>
        <p class="muted">Email: <a href="mailto:{escape_html(CONTACT_EMAIL)}">{escape_html(CONTACT_EMAIL)}</a></p>
        <p class="muted">{escape_html(GRIEVANCE_OFFICER)}</p>
      </div>
    </div>
    <div class="container footer-bottom">
      <span data-i18n="footer_disclaimer">Educational &amp; Simulation Tool Only — Not a SEBI-registered Investment Adviser or Deposit-Taking Bank.</span>
    </div>
  </footer>

  <!-- Sticky Mobile CTA -->
  <div class="sticky-mobile-cta" role="region" aria-label="Quick mobile planner action">
    <a href="/#planner-workspace" data-i18n="sticky_cta" class="btn btn-primary btn-block">Create My FD / RD Plan</a>
  </div>

  <!-- DPDP Cookie & Analytics Consent Banner -->
  <div id="cookie-banner" class="cookie-banner hidden" role="dialog" aria-live="polite" aria-label="Cookie and analytics consent">
    <div class="cookie-inner">
      <p>
        <strong>Privacy &amp; Cookie Notice (India DPDP Act):</strong> We use one essential signed session cookie to
        remember your strategy history &amp; feedback preferences. Allow privacy-safe first-party usage analytics?
      </p>
      <div class="cookie-actions">
        <button id="btn-cookie-essential" type="button" class="btn btn-secondary btn-sm">Essential Only</button>
        <button id="btn-cookie-accept" type="button" class="btn btn-primary btn-sm">Allow Analytics</button>
      </div>
    </div>
  </div>

  <!-- Global Floating Agentic Copilot Pill, Drawer & Toast -->
  <button id="copilot-fab" type="button" class="copilot-fab" aria-haspopup="dialog" aria-controls="copilot-drawer">
    <span>✨ Ask VaultStep AI</span>
  </button>
  <div id="copilot-drawer-backdrop" class="copilot-drawer-backdrop hidden" aria-hidden="true"></div>
  <aside id="copilot-drawer" class="copilot-drawer hidden" role="dialog" aria-modal="true" aria-label="VaultStep Agentic Wealth Copilot">
    <div class="copilot-drawer-head">
      <h2 data-i18n="copilot_h">Agentic Wealth Copilot</h2>
      <button id="btn-close-copilot" type="button" class="btn btn-secondary btn-sm" aria-label="Close Copilot">✕</button>
    </div>
    <p class="muted" data-i18n="copilot_sub">Ask any question—our multi-agent tools check your saved FDs/RDs, break-even math, Section 194A TDS, and uploaded equity mix in real time.</p>
    <div class="sebi-warning-box" role="note">
      <strong>SEBI Educational &amp; Simulation Warning:</strong> VaultStep Copilot provides deterministic tax/break-even math and educational portfolio risk scenarios only—never SEBI-registered Buy/Sell investment advice.
    </div>
    <div class="input-row" aria-label="Proactive FD, RD &amp; Equity questions">
      <button type="button" class="btn btn-secondary btn-sm copilot-chip" data-q="Should I break my 6.5% FD for an 8.2% FD?">Break vs Hold FD?</button>
      <button type="button" class="btn btn-secondary btn-sm copilot-chip" data-q="Audit my FD/RD portfolio for DICGC ₹5L bank exposure and TDS risk">Audit DICGC &amp; TDS</button>
      <button type="button" class="btn btn-secondary btn-sm copilot-chip" data-q="Compare my equity holdings vs FD returns">Equity vs FD Bridge</button>
    </div>
    <form id="copilot-form" class="nl-form" novalidate>
      <div class="nl-row">
        <input id="copilot-prompt" type="text" maxlength="450" placeholder="e.g. Break ₹4L FD @ 6.5% (6M left) for 8.2%? Or audit TDS" aria-label="Ask VaultStep Agentic Copilot" />
        <button id="btn-copilot-ask" type="submit" class="btn btn-primary" data-i18n="copilot_btn">Ask Agentic Copilot</button>
      </div>
      <div class="copilot-controls">
        <div class="chip-row">
          <button type="button" class="chip copilot-chip" data-cp="Should I break my ₹4L FD @ 6.5% with 6 months left and 0.5% penalty to move to 8.2%?">Break-vs-Hold ₹4L FD?</button>
          <button type="button" class="chip copilot-chip" data-cp="Audit my saved FDs and RDs for DICGC ₹5L limits, Section 194A TDS, Form 15G/15H, and maturities.">Audit DICGC &amp; TDS</button>
          <button type="button" class="chip copilot-chip" data-cp="Analyze my uploaded equity holdings and tell me if I should harvest LTCG gains into safe FDs.">Equity → FD Bridge</button>
        </div>
        <label class="muted"><input type="checkbox" id="copilot-live-search" disabled /> Ground with live RBI / NSE web search (SuperAdmin or BYOK)</label>
        <div id="byok-box" class="byok-box hidden">
          <div class="input-row">
            <input id="byok-gemini-key" type="password" maxlength="90" autocomplete="off" spellcheck="false" placeholder="Optional BYOK Gemini API key (sessionStorage only)" aria-label="Optional BYOK Gemini API key" />
            <button id="btn-clear-byok" type="button" class="btn btn-secondary btn-sm">Clear</button>
          </div>
          <small class="muted">Stored only in browser sessionStorage (cleared on tab close). Use a quota-capped key.</small>
        </div>
      </div>
      <div id="copilot-error" class="field-error" role="alert"></div>
    </form>
    <div id="copilot-output" class="hidden" aria-live="polite"></div>
  </aside>
  <div id="toast-banner" class="toast-banner hidden" role="status" aria-live="polite"></div>

  <script src="/static/i18n.js?v=12" defer></script>
  <script src="/static/app.js?v=19" defer></script>
</body>
</html>"""


def render_home_page(csrf_token: str) -> str:
    lump_banks_html = _bank_checkboxes_html("lump_banks")
    goals_banks_html = _bank_checkboxes_html("goals_banks")
    alert_bank_options = _bank_options_html(use_short=False)
    body = f"""
    <section class="hero">
      <div class="hero-copy">
        <span class="pill" data-i18n="hero_pill">India-First • ₹5L DICGC Insured Cap • Section 194A TDS Aware</span>
        <h1 data-i18n="hero_title">Turn Your Savings Into a Clear, Step-by-Step FD &amp; RD Plan</h1>
        <p class="lead" data-i18n="hero_lead">
          Pick your trusted banks (optional), optimize a lump sum for steady monthly income, or plan annual salary increments for recurring Travel &amp; Jewellery goals — explained in plain language.
        </p>
        <div class="hero-cta-row">
          <a href="#planner-workspace" data-i18n="hero_cta_primary" class="btn btn-primary btn-lg">Create My Step-by-Step Plan</a>
          <a href="/rates" data-i18n="hero_cta_secondary" class="btn btn-secondary btn-lg">Explore Bank Interest Rates</a>
        </div>
        <div class="hero-metrics">
          <div class="metric-chip"><strong data-i18n="chip_compound_t">Quarterly Compounding</strong><span data-i18n="chip_compound_s">Indian Bank Standard</span></div>
          <div class="metric-chip"><strong data-i18n="chip_tds_t">₹50k / ₹1L TDS Rules</strong><span data-i18n="chip_tds_s">Sec 194A + Form 15G/15H</span></div>
          <div class="metric-chip"><strong data-i18n="chip_ai_t">Plain-English Steps</strong><span data-i18n="chip_ai_s">Learns From Feedback</span></div>
        </div>
      </div>
      <div class="hero-visual">
        <img src="/og-image.png" alt="VaultStep visual preview showing ascending FD and RD step-up returns" class="hero-card-img" width="600" height="315" />
      </div>
    </section>

    <!-- Collapsible 30-Second Guide (does not crowd the planner) -->
    <details class="guide-toggle">
      <summary data-i18n="guide_toggle_summary">New to Indian FD &amp; RD rules? Tap for a 30-second plain-English guide ▾</summary>
      <div class="guide-grid">
        <div class="guide-card">
          <strong data-i18n="g1_t">1. ₹5 Lakh DICGC Safety Cap</strong>
          <p data-i18n="g1_b">RBI's DICGC insures up to ₹5,00,000 (principal + interest) per bank. VaultStep automatically splits larger amounts across banks.</p>
        </div>
        <div class="guide-card">
          <strong data-i18n="g2_t">2. Monthly Income vs. Growth</strong>
          <p data-i18n="g2_b">Non-cumulative FDs pay monthly income directly to your bank account; cumulative FDs compound quarterly to grow your lump sum.</p>
        </div>
        <div class="guide-card">
          <strong data-i18n="g3_t">3. Section 194A TDS Limits</strong>
          <p data-i18n="g3_b">Banks deduct 10% TDS if annual interest exceeds ₹50,000 (₹1,00,000 for Senior Citizens 60+). Eligible savers can submit Form 15G/15H.</p>
        </div>
        <div class="guide-card">
          <strong data-i18n="g4_t">4. Split-RD Emergency Trick</strong>
          <p data-i18n="g4_b">Instead of one big RD for Jewellery or Travel, splitting into two smaller RDs lets you break only one in an emergency.</p>
        </div>
      </div>
    </details>

    <!-- 1-Click Starter Goal Cards -->
    <section class="starter-section" aria-label="Quick start scenarios">
      <div class="starter-grid">
        <button type="button" class="starter-card chip-trigger" data-preset="lump">
          <span class="starter-badge">Lump Sum</span>
          <strong data-i18n="sc1_t">Earn Monthly Income from ₹10L</strong>
          <span class="muted" data-i18n="sc1_s">Safe multi-bank FD split + liquidity ladder</span>
        </button>
        <button type="button" class="starter-card chip-trigger" data-preset="goals">
          <span class="starter-badge">Monthly + Step-Up</span>
          <strong data-i18n="sc2_t">Save Monthly for Travel &amp; Jewellery</strong>
          <span class="muted" data-i18n="sc2_s">₹35k/mo + 10% raise → 1Y Travel &amp; 3Y Jewellery</span>
        </button>
        <button type="button" class="starter-card chip-trigger" data-preset="senior">
          <span class="starter-badge">Senior 60+</span>
          <strong data-i18n="sc3_t">Safe PSU Monthly Income (₹15L)</strong>
          <span class="muted" data-i18n="sc3_s">+0.50% senior rate &amp; ₹1L TDS protection</span>
        </button>
      </div>
    </section>

    <section id="alert-banner-area" class="alert-strip hidden" aria-live="polite"></section>

    <section id="planner-workspace" class="planner-grid">
      <div class="card">
        <div class="card-header">
          <h2 data-i18n="sec1_title">1. Tell Us Your Goal or Choose Inputs</h2>
          <button id="btn-reset-session" type="button" class="btn-link" data-i18n="btn_reset" title="Clear session history and learned preferences">Reset Session Data</button>
        </div>

        <!-- Natural Language AI Prompt -->
        <form id="nl-form" class="nl-box" novalidate>
          <label for="nl-prompt" data-i18n="nl_label">Ask in plain language (we automatically extract amounts, goals &amp; timelines):</label>
          <textarea id="nl-prompt" name="prompt" rows="2" maxlength="350"
            data-i18n-placeholder="nl_placeholder"
            placeholder="e.g. I have 10 lakh and need constant monthly income"></textarea>
          <div class="nl-actions-row">
            <small id="nl-char-count" class="muted">0 / 350 chars</small>
            <button id="btn-nl-submit" type="submit" class="btn btn-primary btn-sm" data-i18n="btn_auto_plan">Build Plan Automatically</button>
          </div>
          <span id="nl-error" class="field-error" role="alert"></span>
          <div class="preset-chips">
            <span class="muted" data-i18n="try_scenarios">Quick examples:</span>
            <button type="button" class="chip" data-preset="lump" data-i18n="preset_lump">₹10L Lump Sum + Monthly Income</button>
            <button type="button" class="chip" data-preset="goals" data-i18n="preset_goals">₹35k/mo + 10% Increment (Travel 1Y + Jewellery 3Y)</button>
            <button type="button" class="chip" data-preset="senior" data-i18n="preset_senior">Senior Citizen ₹15L Safe PSU Income</button>
          </div>
        </form>

        <!-- Mode Switcher Tabs -->
        <div class="tabs" role="tablist" aria-label="Planning mode">
          <button id="tab-lump" type="button" role="tab" aria-selected="true" class="tab active" data-mode="lump_sum" data-i18n="tab_lump">
            Lump-Sum Income &amp; Safety Ladder
          </button>
          <button id="tab-goals" type="button" role="tab" aria-selected="false" class="tab" data-mode="monthly_goals" data-i18n="tab_goals">
            Monthly Savings + Increment Goals
          </button>
        </div>

        <!-- Mode A Form -->
        <form id="lump-form" class="mode-form" novalidate>
          <div class="form-field">
            <div class="label-with-hint">
              <label for="corpus_inr" data-i18n="lbl_corpus">1. How much do you want to invest? (₹)</label>
              <span class="hint-badge" id="corpus_hint">₹10,00,000 (10.00 Lakhs)</span>
            </div>
            <input id="corpus_inr" name="corpus_inr" type="number" min="5000" max="100000000" step="1000" value="1000000" required />
            <div class="amt-row">
              <span class="muted quick-lbl" data-i18n="lbl_quick_pick">Quick pick:</span>
              <div class="amt-chips">
                <button type="button" class="chip amt-chip" data-target="corpus_inr" data-val="200000">₹2L</button>
                <button type="button" class="chip amt-chip" data-target="corpus_inr" data-val="500000">₹5L</button>
                <button type="button" class="chip amt-chip" data-target="corpus_inr" data-val="1000000">₹10L</button>
                <button type="button" class="chip amt-chip" data-target="corpus_inr" data-val="2500000">₹25L</button>
              </div>
            </div>
            <span class="field-error" data-err="corpus_inr"></span>
          </div>

          <div class="form-field">
            <label data-i18n="lbl_lump_goal">2. What do you want from this money?</label>
            <div class="purpose-toggle" role="radiogroup" aria-label="Lump sum goal">
              <button type="button" id="btn-purpose-income" class="purpose-btn active" data-purpose="income">
                <strong data-i18n="purpose_income_t">Monthly Income</strong>
                <span data-i18n="purpose_income_s">Fixed payout every month</span>
              </button>
              <button type="button" id="btn-purpose-growth" class="purpose-btn" data-purpose="growth">
                <strong data-i18n="purpose_growth_t">Grow My Money</strong>
                <span data-i18n="purpose_growth_s">Reinvest all interest for max returns</span>
              </button>
            </div>
          </div>

          <div id="monthly-income-box" class="form-field">
            <div class="label-with-hint">
              <label for="expected_monthly_income_inr" data-i18n="lbl_expected_income">Target Monthly Income (₹/month)</label>
              <span class="hint-badge" id="income_hint">₹5,500/mo</span>
            </div>
            <input id="expected_monthly_income_inr" name="expected_monthly_income_inr" type="number" min="0" max="10000000" step="500" value="5500" />
            <div class="amt-row">
              <span class="muted quick-lbl" id="income_realistic_note">Realistic pure interest on ₹10.00 Lakhs: up to ~₹6,000/mo</span>
              <div class="amt-chips">
                <button type="button" class="chip amt-chip" data-target="expected_monthly_income_inr" data-val="3000">₹3k</button>
                <button type="button" class="chip amt-chip" data-target="expected_monthly_income_inr" data-val="5500">₹5.5k</button>
                <button type="button" class="chip amt-chip" data-target="expected_monthly_income_inr" data-val="10000">₹10k</button>
              </div>
            </div>
            <span class="field-error" data-err="expected_monthly_income_inr"></span>
          </div>

          <div id="growth-mode-note" class="info-box hidden" data-i18n="growth_mode_note">
            All interest compounds quarterly inside your FDs so you get maximum wealth at maturity (no monthly withdrawal).
          </div>

          <div class="form-field">
            <div class="label-with-hint">
              <label for="horizon_months" data-i18n="lbl_horizon">3. For how long? (Duration in Months)</label>
              <span class="hint-badge" id="horizon_hint">36 months (3.0 Years)</span>
            </div>
            <input id="horizon_months" name="horizon_months" type="number" min="6" max="120" value="36" required />
            <div class="amt-row">
              <span class="muted quick-lbl" data-i18n="lbl_quick_pick">Quick pick:</span>
              <div class="amt-chips">
                <button type="button" class="chip amt-chip" data-target="horizon_months" data-val="12">1 Yr</button>
                <button type="button" class="chip amt-chip" data-target="horizon_months" data-val="24">2 Yrs</button>
                <button type="button" class="chip amt-chip" data-target="horizon_months" data-val="36">3 Yrs</button>
                <button type="button" class="chip amt-chip" data-target="horizon_months" data-val="60">5 Yrs</button>
              </div>
            </div>
            <span class="field-error" data-err="horizon_months"></span>
          </div>

          <details class="adv-settings">
            <summary data-i18n="adv_summary">Optional: Choose Specific Banks, Tax Bracket, Senior Citizen &amp; RBI Outlook ▾</summary>
            <div class="adv-body">
              <div class="form-grid">
                <div class="form-field">
                  <label for="lump_tax_slab" data-i18n="lbl_tax_slab">Your Tax Bracket</label>
                  <select id="lump_tax_slab" name="tax_slab_pct">
                    <option value="0">0% (Exempt / Nil Tax)</option>
                    <option value="5">5%</option>
                    <option value="10">10%</option>
                    <option value="15">15%</option>
                    <option value="20" selected>20%</option>
                    <option value="30">30%</option>
                  </select>
                </div>
                <div class="form-field">
                  <label for="lump_policy" data-i18n="lbl_policy">Expected Interest Rate Trend (RBI)</label>
                  <select id="lump_policy" name="policy_stance">
                    <option value="RATE_CUT_EXPECTED" selected>Rate-Cut Expected (Lock Longer Tenures)</option>
                    <option value="HOLD_NEUTRAL">Neutral / Hold (Capture 400D–444D Specials)</option>
                    <option value="RATE_HIKE_EXPECTED">Rate-Hike Expected (Stay Short &amp; Liquid)</option>
                  </select>
                </div>
              </div>
              <div class="form-field checkboxes">
                <label><input type="checkbox" name="senior_citizen" id="lump_senior" /> <span data-i18n="lbl_senior">Senior Citizen (Age 60+: +0.50% extra rate &amp; ₹1L TDS limit)</span></label>
                <label><input type="checkbox" name="reinvest_interest" id="lump_reinvest" checked /> <span data-i18n="lbl_reinvest">Auto-sweep spare monthly interest into a Recurring Deposit (RD)</span></label>
              </div>
              <div class="tier-group">
                <span class="tier-label" data-i18n="lbl_tiers">Allowed Bank Types:</span>
                <label><input type="checkbox" name="lump_tiers" value="PSU" checked /> PSU (SBI, BoB, PNB, Canara)</label>
                <label><input type="checkbox" name="lump_tiers" value="PRIVATE" checked /> Private (HDFC, ICICI, Axis, Kotak)</label>
                <label><input type="checkbox" name="lump_tiers" value="SFB" checked /> Small Finance Banks (≤₹5L DICGC)</label>
              </div>
              <div class="bank-picker">
                <span class="tier-label" data-i18n="lbl_banks_opt">Optional: Prefer Specific Banks / Institutions (leave unchecked for best rates across allowed tiers):</span>
                <div class="bank-chips">
{lump_banks_html}
                </div>
              </div>
            </div>
          </details>
          <span class="field-error" data-err="allowed_bank_tiers"></span>
          <div id="lump-form-error" class="form-alert hidden" role="alert"></div>
          <button id="btn-lump-submit" type="submit" class="btn btn-primary btn-block" data-i18n="btn_calc_lump">Show My Lump-Sum Step-by-Step Plan</button>
        </form>

        <!-- Mode B Form -->
        <form id="goals-form" class="mode-form hidden" novalidate>
          <div class="form-grid">
            <div class="form-field">
              <label for="monthly_savings_inr" data-i18n="lbl_monthly_savings">How Much Can You Save Per Month Today? (₹)</label>
              <input id="monthly_savings_inr" name="monthly_savings_inr" type="number" min="500" max="10000000" step="500" value="35000" required />
              <div class="amt-chips">
                <button type="button" class="chip amt-chip" data-target="monthly_savings_inr" data-val="15000">₹15k</button>
                <button type="button" class="chip amt-chip" data-target="monthly_savings_inr" data-val="35000">₹35k</button>
                <button type="button" class="chip amt-chip" data-target="monthly_savings_inr" data-val="50000">₹50k</button>
                <button type="button" class="chip amt-chip" data-target="monthly_savings_inr" data-val="75000">₹75k</button>
              </div>
              <span class="field-error" data-err="monthly_savings_inr"></span>
            </div>
            <div class="form-field">
              <label for="annual_step_up_pct" data-i18n="lbl_step_up">Expected Annual Salary / Savings Increment (%)</label>
              <input id="annual_step_up_pct" name="annual_step_up_pct" type="number" min="0" max="50" step="1" value="10" required />
              <span class="field-error" data-err="annual_step_up_pct"></span>
            </div>
          </div>

          <div class="goals-list-header">
            <h3 data-i18n="goals_header">Your Recurring Life Goals (Travel, Jewellery, Gadgets, Education)</h3>
            <button id="btn-add-goal" type="button" class="btn btn-secondary btn-sm" data-i18n="btn_add_goal">+ Add Another Goal</button>
          </div>
          <div id="goals-rows"></div>
          <span class="field-error" data-err="goals"></span>

          <details class="adv-settings">
            <summary data-i18n="adv_summary">Optional: Choose Specific Banks, Tax Bracket, Senior Citizen &amp; RBI Outlook ▾</summary>
            <div class="adv-body">
              <div class="form-grid">
                <div class="form-field">
                  <label for="goals_tax_slab" data-i18n="lbl_tax_slab">Your Tax Bracket</label>
                  <select id="goals_tax_slab" name="tax_slab_pct">
                    <option value="0">0%</option>
                    <option value="5">5%</option>
                    <option value="10">10%</option>
                    <option value="15">15%</option>
                    <option value="20" selected>20%</option>
                    <option value="30">30%</option>
                  </select>
                </div>
                <div class="form-field">
                  <label for="goals_policy" data-i18n="lbl_policy">Expected Interest Rate Trend (RBI)</label>
                  <select id="goals_policy" name="policy_stance">
                    <option value="RATE_CUT_EXPECTED" selected>Rate-Cut Expected</option>
                    <option value="HOLD_NEUTRAL">Neutral / Hold</option>
                    <option value="RATE_HIKE_EXPECTED">Rate-Hike Expected</option>
                  </select>
                </div>
              </div>
              <div class="form-field checkboxes">
                <label><input type="checkbox" id="goals_inflation" checked /> <span data-i18n="lbl_inflation">Adjust future goal cost for inflation (recommended for Gold &amp; Travel)</span></label>
                <label><input type="checkbox" id="goals_senior" /> <span data-i18n="lbl_senior">Senior Citizen (Age 60+: +0.50% extra rate &amp; ₹1L TDS limit)</span></label>
              </div>
              <div class="tier-group">
                <span class="tier-label" data-i18n="lbl_tiers">Allowed Bank Types:</span>
                <label><input type="checkbox" name="goals_tiers" value="PSU" checked /> PSU</label>
                <label><input type="checkbox" name="goals_tiers" value="PRIVATE" checked /> Private</label>
                <label><input type="checkbox" name="goals_tiers" value="SFB" checked /> SFB</label>
              </div>
              <div class="bank-picker">
                <span class="tier-label" data-i18n="lbl_banks_opt">Optional: Prefer Specific Banks / Institutions (leave unchecked for best rates across allowed tiers):</span>
                <div class="bank-chips">
{goals_banks_html}
                </div>
              </div>
            </div>
          </details>
          <div id="goals-form-error" class="form-alert hidden" role="alert"></div>
          <button id="btn-goals-submit" type="submit" class="btn btn-primary btn-block" data-i18n="btn_calc_goals">Show My Increment &amp; Goal Plan</button>
        </form>
      </div>

      <!-- Results & Intelligence Column -->
      <div class="card results-card">
        <div class="card-header">
          <h2 data-i18n="sec2_title">2. Your Personalized Strategy &amp; Execution Playbook</h2>
          <span id="loading-pill" class="loading-pill hidden"><span class="spinner spinner-sm" aria-hidden="true"></span> Computing exact ₹ math...</span>
        </div>

        <div id="results-empty" class="empty-state">
          <p data-i18n="empty_state">Choose a quick-start card above or enter your numbers on the left to see exact deposit splits, post-tax monthly cashflows, and expandable step-by-step booking instructions.</p>
          <button type="button" class="btn btn-secondary btn-sm chip-trigger" data-preset="lump" data-i18n="btn_try_sample">Try Sample ₹10 Lakh Plan</button>
        </div>

        <div id="results-content" class="hidden" aria-live="polite"></div>
      </div>
    </section>

    <!-- Learned Preferences, Rate Alert Quick Form & Session History -->
    <section class="lower-grid">
      <div class="card">
        <h2 data-i18n="sec3_title">Your Adaptive Profile &amp; Recent Searches</h2>
        <div id="learned-profile-box" class="info-box"><span class="loading-inline"><span class="spinner" aria-hidden="true"></span> Loading session preferences...</span></div>
        <h3 data-i18n="sec3_history">Saved Plans in This Session</h3>
        <ul id="session-history-list" class="history-list">
          <li class="muted">No saved requests yet in this session.</li>
        </ul>
      </div>

      <div class="card">
        <h2 data-i18n="sec4_title">Get Notified When Bank Rates Change</h2>
        <p class="muted" data-i18n="sec4_desc">Set a target interest rate. We alert you here whenever your selected bank moves above or below it.</p>
        <form id="quick-alert-form" class="alert-form" novalidate>
          <div class="form-field">
            <label for="alert_bank_id" data-i18n="lbl_bank">Bank</label>
            <select id="alert_bank_id" name="bank_id">
{alert_bank_options}
            </select>
          </div>
          <div class="form-grid-2">
            <div class="form-field">
              <label for="alert_direction" data-i18n="lbl_trigger_cond">Trigger Condition</label>
              <select id="alert_direction" name="direction">
                <option value="ABOVE_OR_EQUAL">Rate rises ≥ target</option>
                <option value="BELOW_OR_EQUAL">Rate drops ≤ target</option>
              </select>
            </div>
            <div class="form-field">
              <label for="alert_target_rate" data-i18n="lbl_target_fd_rate">Target FD Rate (% p.a.)</label>
              <input id="alert_target_rate" name="target_rate" type="number" step="0.05" min="3" max="12" value="7.50" required />
            </div>
          </div>
          <div id="alert-form-error" class="field-error" role="alert"></div>
          <button id="btn-alert-submit" type="submit" class="btn btn-secondary btn-block" data-i18n="btn_create_alert">Save Rate Alert</button>
        </form>
        <div id="active-alerts-box" class="alerts-list"></div>
      </div>
    </section>
    """
    return _layout("/", csrf_token, body)


def render_rates_page(csrf_token: str) -> str:
    sim_bank_options = _bank_options_html(use_short=True)
    body = f"""
    <section class="page-header">
      <h1 data-i18n="rates_title">Indian Bank FD &amp; RD Rate Matrix &amp; Alert Simulator</h1>
      <p class="muted" data-i18n="rates_sub">Track PSU, Private, and Small Finance Bank slabs. Test RBI-driven rate changes below to watch your active alerts trigger immediately.</p>
    </section>

    <section class="card">
      <div class="toolbar">
        <div class="filter-group">
          <label for="tier-filter" data-i18n="rates_filter_lbl">Filter Bank Tier:</label>
          <select id="tier-filter">
            <option value="" data-i18n="rates_tier_all">All Tiers</option>
            <option value="PSU">PSU Banks</option>
            <option value="PRIVATE">Private Banks</option>
            <option value="SFB">Small Finance Banks</option>
          </select>
        </div>
        <form id="simulate-rate-form" class="sim-form">
          <label for="sim-bank" data-i18n="rates_sim_lbl">Simulate Rate Move:</label>
          <select id="sim-bank" name="bank_id">
{sim_bank_options}
          </select>
          <select id="sim-delta" name="delta_bps">
            <option value="25">+25 bps (+0.25%)</option>
            <option value="50">+50 bps (+0.50%)</option>
            <option value="-25">-25 bps (-0.25%)</option>
            <option value="-50">-50 bps (-0.50%)</option>
          </select>
          <button type="submit" class="btn btn-primary btn-sm" data-i18n="rates_btn_shift">Apply Market Shift</button>
        </form>
      </div>
      <div id="admin-rate-box" class="info-box hidden">
        <strong>Admin Rate Publisher (RBAC Verified):</strong> You are signed in with Admin privileges — rate updates published below update official tracked slabs across all users.
      </div>
      <div id="sim-status" class="info-box hidden" aria-live="polite"></div>
      <div class="table-wrap">
        <table class="data-table" id="rates-table">
          <thead>
            <tr>
              <th data-i18n="rates_th_bank">Bank</th>
              <th data-i18n="rates_th_tier">Tier</th>
              <th data-i18n="rates_th_tenure">Tenure</th>
              <th data-i18n="rates_th_reg_fd">Regular FD</th>
              <th data-i18n="rates_th_sen_fd">Senior FD</th>
              <th data-i18n="rates_th_reg_rd">Regular RD</th>
              <th data-i18n="rates_th_sen_rd">Senior RD</th>
            </tr>
          </thead>
          <tbody>
            <tr><td colspan="7" class="muted"><span class="loading-inline"><span class="spinner" aria-hidden="true"></span> Loading bank rate snapshots...</span></td></tr>
          </tbody>
        </table>
      </div>
      <div id="rates-pager" class="pager-bar hidden"></div>
    </section>
    """
    return _layout("/rates", csrf_token, body)


def render_portfolio_page(csrf_token: str) -> str:
    dep_bank_options = _bank_options_html(use_short=False)
    body = f"""
    <section class="page-header">
      <div class="label-with-hint">
        <div>
          <h1 data-i18n="port_title">My Existing FDs, RDs &amp; Maturity Alerts</h1>
          <p class="muted" data-i18n="port_sub">Track deposits across family members, get alerted 1 month &amp; 5 days before maturity, and view personalized reinvestment strategies.</p>
        </div>
        <button id="btn-load-sample-portfolio" type="button" class="btn btn-secondary btn-sm" data-i18n="btn_sample_port">Load Sample Family Deposits (4-Day &amp; 22-Day Alerts)</button>
      </div>
    </section>

    <section id="portfolio-alerts-banner" class="alert-strip hidden" aria-live="polite"></section>

    <div class="tabs" role="tablist" aria-label="Portfolio asset tabs">
      <button id="tab-port-fdrd" type="button" class="tab active" role="tab" aria-selected="true">🏦 FD &amp; RD Deposits + Alerts</button>
      <button id="tab-port-equity" type="button" class="tab" role="tab" aria-selected="false">📈 Equity XLS Analyzer &amp; Live Monitor</button>
    </div>

    <section id="panel-port-fdrd" class="planner-grid">
      <div class="card">
        <h2 data-i18n="port_add_h">Add Existing FD or RD</h2>
        <form id="portfolio-form" class="mode-form" novalidate>
          <div class="form-grid">
            <div class="form-field">
              <label for="dep_holder_name" data-i18n="lbl_holder">Account Holder / Family Member</label>
              <input id="dep_holder_name" name="holder_name" type="text" maxlength="50" value="Self" required />
              <span class="field-error" data-err="holder_name"></span>
            </div>
            <div class="form-field">
              <label for="dep_bank_id" data-i18n="lbl_bank">Bank</label>
              <select id="dep_bank_id" name="bank_id">
{dep_bank_options}
              </select>
            </div>
            <div class="form-field">
              <label for="dep_type" data-i18n="lbl_dep_type">Deposit Type</label>
              <select id="dep_type" name="deposit_type">
                <option value="FD">Fixed Deposit (FD)</option>
                <option value="RD">Recurring Deposit (RD)</option>
              </select>
            </div>
            <div class="form-field">
              <label for="dep_amount" data-i18n="lbl_dep_amt">Principal (FD) or Monthly Installment (RD) (₹)</label>
              <input id="dep_amount" name="principal_or_monthly_inr" type="number" min="500" max="100000000" step="500" value="300000" required />
              <span class="field-error" data-err="principal_or_monthly_inr"></span>
            </div>
            <div class="form-field">
              <label for="dep_rate" data-i18n="lbl_dep_rate">Interest Rate (% p.a.)</label>
              <input id="dep_rate" name="interest_rate_pct" type="number" min="2" max="15" step="0.05" value="6.75" required />
              <span class="field-error" data-err="interest_rate_pct"></span>
            </div>
            <div class="form-field">
              <label for="dep_start" data-i18n="lbl_start_dt">Start Date</label>
              <input id="dep_start" name="start_date" type="date" required />
              <span class="field-error" data-err="start_date"></span>
            </div>
            <div class="form-field">
              <label for="dep_maturity" data-i18n="lbl_mat_dt">Maturity Date</label>
              <input id="dep_maturity" name="maturity_date" type="date" required />
              <span class="field-error" data-err="maturity_date"></span>
            </div>
            <div class="form-field checkboxes">
              <label><input type="checkbox" id="dep_senior" /> <span data-i18n="lbl_holder_senior">Holder is Senior Citizen (60+)</span></label>
              <label><input type="checkbox" id="dep_auto_renew" /> <span data-i18n="lbl_auto_renew">Bank Auto-Renew is currently ON</span></label>
            </div>
          </div>
          <div class="form-field">
            <label for="dep_notes" data-i18n="lbl_notes">Goal / Note (Optional)</label>
            <input id="dep_notes" name="notes" type="text" maxlength="160" placeholder="e.g. Emergency FD or Car down payment" />
          </div>
          <div id="portfolio-form-error" class="form-alert hidden" role="alert"></div>
          <button id="btn-portfolio-submit" type="submit" class="btn btn-primary btn-block" data-i18n="btn_save_dep">Save Deposit &amp; Check Alerts</button>
        </form>
      </div>

      <div class="card">
        <div class="card-header">
          <h2 data-i18n="port_list_h">Tracked Deposits &amp; Reinvestment Playbook</h2>
          <select id="port-policy-select" aria-label="Reinvestment policy outlook">
            <option value="RATE_CUT_EXPECTED" selected>Rate-Cut Expected</option>
            <option value="HOLD_NEUTRAL">Neutral / Hold</option>
            <option value="RATE_HIKE_EXPECTED">Rate-Hike Expected</option>
          </select>
        </div>
        <div id="portfolio-summary-kpis" class="kpi-grid"></div>
        <div id="portfolio-dicgc-box"></div>
        <div id="portfolio-list" class="split-cards">
          <p class="muted loading-inline"><span class="spinner" aria-hidden="true"></span> Loading your deposits...</p>
        </div>
        <div id="portfolio-pager" class="pager-bar hidden"></div>
      </div>
    </section>

    <!-- Unique Indian Equity XLS/CSV + FD/RD Wealth Bridge & Multi-Agent Analyzer -->
    <section id="panel-port-equity" class="card copilot-section hidden">
      <div class="card-header">
        <div>
          <h2 data-i18n="eq_bridge_h">Equity XLS / CSV Portfolio Analyzer &amp; FD/RD Rebalance Bridge</h2>
          <p class="muted" data-i18n="eq_bridge_sub">Upload your broker .xlsx or .csv holdings (PAN/Aadhaar scrubbed automatically) to monitor sector concentration, LTCG/STCG tax windows, earnings watchpoints, and profit-to-FD sweeps.</p>
        </div>
        <button id="btn-load-sample-equity" type="button" class="btn btn-secondary btn-sm" data-i18n="eq_btn_sample">Load Sample Equity Portfolio (8 Stocks)</button>
      </div>
      <div id="equity-abnormal-banner" class="alert-strip hidden" role="alert" aria-live="assertive"></div>
      <div class="sebi-warning-box" role="note">
        <strong>SEBI Regulatory Warning (Educational Simulation):</strong> VaultStep is NOT a SEBI-registered Investment Adviser or Research Analyst. Stock concentration flags, LTCG/STCG tax windows, earnings watchpoints, and profit-to-FD suggestions are AI-assisted educational analytics—not Buy/Sell recommendations or price predictions.
      </div>
      <form id="equity-upload-form" class="mode-form" novalidate>
        <div class="eq-upload-grid">
          <div class="form-field">
            <label for="equity-file">Broker Holdings File (.xlsx, .csv, .xls — max 512 KB)</label>
            <input id="equity-file" type="file" accept=".xlsx,.csv,.xls,.txt" />
          </div>
          <div class="form-field">
            <label for="equity-goal">Monitoring &amp; Analytics Goal</label>
            <input id="equity-goal" type="text" maxlength="240" value="Monitor my equity portfolio for concentration, earnings risks, STCG/LTCG tax, and safe FD profit-sweep ideas." />
          </div>
          <button id="btn-equity-analyze" type="submit" class="btn btn-primary" data-i18n="eq_btn_analyze">Upload &amp; Run Agentic Analysis</button>
        </div>
        <div class="eq-actions-row">
          <label class="muted"><input type="checkbox" id="equity-live-search" disabled /> Include live NSE earnings &amp; disclosure web search (SuperAdmin only)</label>
          <label class="muted"><input type="checkbox" id="equity-auto-monitor" checked /> Real-time anomaly monitor (60s auto-scan)</label>
          <button id="btn-equity-ask-only" type="button" class="btn btn-secondary btn-sm">Re-Run Goal on Current Holdings</button>
          <button id="btn-clear-equity" type="button" class="btn btn-secondary btn-sm">Clear Equity Data (DPDP)</button>
        </div>
        <div id="equity-error" class="form-alert hidden" role="alert"></div>
      </form>
      <div id="equity-kpis" class="kpi-grid hidden"></div>
      <div id="equity-insights" class="hidden"></div>
      <div id="equity-copilot-box" class="hidden" aria-live="polite"></div>
      <div id="equity-table-wrap" class="table-wrap hidden">
        <table class="data-table" id="equity-holdings-table">
          <thead>
            <tr>
              <th>Stock</th>
              <th>Sector</th>
              <th>Invested / Current</th>
              <th>P&amp;L</th>
              <th>Weight &amp; Tax</th>
              <th>Educational Action Cue &amp; Watch</th>
            </tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
    </section>
    """
    return _layout("/portfolio", csrf_token, body)


def render_account_page(csrf_token: str) -> str:
    body = """
    <section class="page-header">
      <h1 data-i18n="acc_title">Account, Family Roles &amp; Access Control</h1>
      <p class="muted" data-i18n="acc_sub">Guest planning works without signing in. Create an optional profile to sync deposits across sessions or enable Senior Citizen / Rate Admin capabilities.</p>
    </section>

    <section id="account-status-card" class="card info-box">
      <span class="loading-inline"><span class="spinner" aria-hidden="true"></span> Loading current session identity...</span>
    </section>

    <section class="lower-grid">
      <div class="card">
        <h2 data-i18n="acc_login_h">Sign In</h2>
        <form id="login-form" class="mode-form" novalidate>
          <div class="form-field">
            <label for="login_username" data-i18n="acc_lbl_user">Username</label>
            <input id="login_username" type="text" maxlength="32" required placeholder="e.g. sachin_saver" />
            <span class="field-error" data-err="username"></span>
          </div>
          <div class="form-field">
            <label for="login_password" data-i18n="acc_lbl_pass">Password</label>
            <input id="login_password" type="password" maxlength="128" required />
            <span class="field-error" data-err="password"></span>
          </div>
          <div id="login-totp-row" class="form-field hidden">
            <label for="login_totp_code">6-Digit Authenticator Code (MFA)</label>
            <input id="login_totp_code" type="text" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" placeholder="123456" />
          </div>
          <div id="login-form-error" class="form-alert hidden" role="alert"></div>
          <button type="submit" class="btn btn-primary btn-block" data-i18n="acc_btn_signin">Sign In</button>
          <button id="btn-passkey-login" type="button" class="btn btn-secondary btn-block">Sign in with Passkey / Fingerprint</button>
        </form>
      </div>

      <div class="card">
        <h2 data-i18n="acc_reg_h">Create Account &amp; Choose Role</h2>
        <form id="register-form" class="mode-form" novalidate>
          <div class="form-field">
            <label for="reg_username" data-i18n="acc_lbl_user">Username</label>
            <input id="reg_username" type="text" maxlength="32" required placeholder="3–32 chars (letters, numbers, ., _)" />
            <span class="field-error" data-err="username"></span>
          </div>
          <div class="form-field">
            <label for="reg_display" data-i18n="acc_lbl_display">Display Name</label>
            <input id="reg_display" type="text" maxlength="60" placeholder="e.g. Sachin Sharma" />
          </div>
          <div class="form-grid-2">
            <div class="form-field">
              <label for="reg_email" data-i18n="acc_lbl_email_opt">Email (Optional — for Alerts)</label>
              <input id="reg_email" type="email" maxlength="120" placeholder="e.g. sachin@example.com" />
              <span class="field-error" data-err="email"></span>
            </div>
            <div class="form-field">
              <label for="reg_phone" data-i18n="acc_lbl_phone_opt">WhatsApp / SMS Number (Optional)</label>
              <input id="reg_phone" type="tel" maxlength="20" placeholder="e.g. 9876543210 or +919876543210" />
              <span class="field-error" data-err="phone"></span>
            </div>
          </div>
          <div class="form-field">
            <label for="reg_notify_channel" data-i18n="acc_lbl_notify_chan">Alert Delivery Channel (5D / 1M Maturity &amp; Rate Alerts)</label>
            <select id="reg_notify_channel">
              <option value="" selected>Auto (Email / WhatsApp / SMS if entered, else In-App)</option>
              <option value="ALL">All Configured Channels (Email + WhatsApp + SMS)</option>
              <option value="EMAIL">Email Only</option>
              <option value="WHATSAPP">WhatsApp Only</option>
              <option value="SMS">SMS Text Only</option>
              <option value="IN_APP">In-App Alerts Only</option>
            </select>
            <span class="field-error" data-err="notify_channel"></span>
          </div>
          <div class="form-field">
            <label for="reg_role" data-i18n="acc_lbl_role">Role</label>
            <select id="reg_role">
              <option value="USER" selected>Individual / Family Saver (USER)</option>
              <option value="SENIOR">Senior Citizen 60+ (SENIOR — +0.50% &amp; ₹1L TDS)</option>
              <option value="ADMIN">Bank Rate Admin (ADMIN)</option>
              <option value="SUPERADMIN">Super Admin (SUPERADMIN — First-User Owner Setup)</option>
            </select>
          </div>
          <div id="reg_bootstrap_hint" class="info-box hidden"></div>
          <div id="reg_admin_code_box" class="form-field hidden">
            <label for="reg_admin_code" data-i18n="acc_lbl_invite">Admin Invite Code</label>
            <input id="reg_admin_code" type="password" maxlength="100" placeholder="Enter admin invite code" />
            <span class="field-error" data-err="admin_invite_code"></span>
          </div>
          <div class="form-field">
            <label for="reg_password" data-i18n="acc_lbl_reg_pass">Password (min 8 chars, include letter &amp; number)</label>
            <input id="reg_password" type="password" minlength="8" maxlength="128" required />
            <span class="field-error" data-err="password"></span>
          </div>
          <div id="register-form-error" class="form-alert hidden" role="alert"></div>
          <button type="submit" class="btn btn-accent btn-block" data-i18n="acc_btn_create">Create Account &amp; Sign In</button>
        </form>
      </div>
    </section>

    <section id="notify-settings-panel" class="card hidden">
      <div class="card-header">
        <div>
          <h2 data-i18n="notify_panel_h">Maturity &amp; Rate Alert Channels (Email / WhatsApp / SMS)</h2>
          <p class="muted" data-i18n="notify_panel_sub">Configure where VaultStep dispatches 5-day urgent, 1-month maturity reminders, and triggered bank rate alerts.</p>
        </div>
        <button id="btn-send-test-notify" type="button" class="btn btn-primary btn-sm" data-i18n="btn_test_notify">Send Test Alert</button>
      </div>
      <form id="notify-settings-form" class="mode-form" novalidate>
        <div class="form-grid">
          <div class="form-field">
            <label for="prof_email" data-i18n="lbl_email_addr">Email Address</label>
            <input id="prof_email" type="email" maxlength="120" placeholder="you@example.com" />
          </div>
          <div class="form-field">
            <label for="prof_phone" data-i18n="lbl_mobile_num">WhatsApp / SMS Mobile Number</label>
            <input id="prof_phone" type="tel" maxlength="20" placeholder="9876543210 or +919876543210" />
          </div>
          <div class="form-field">
            <label for="prof_notify_channel" data-i18n="lbl_pref_chan">Preferred Delivery Channel</label>
            <select id="prof_notify_channel">
              <option value="IN_APP">In-App Alerts Only</option>
              <option value="EMAIL">Email Only</option>
              <option value="WHATSAPP">WhatsApp Only</option>
              <option value="SMS">SMS Text Only</option>
              <option value="ALL">All Configured Channels (Email + WhatsApp + SMS)</option>
            </select>
          </div>
        </div>
        <div id="notify-save-status" class="info-box hidden" aria-live="polite"></div>
        <button type="submit" class="btn btn-secondary btn-sm" data-i18n="btn_save_notify">Save Notification Settings</button>
      </form>
      <h3 class="superadmin-sub-heading" data-i18n="outbox_h">Dispatched Notification Outbox</h3>
      <div class="table-wrap">
        <table class="data-table" id="notify-outbox-table">
          <thead>
            <tr>
              <th>Channel</th>
              <th>Recipient</th>
              <th>Trigger</th>
              <th>Message</th>
              <th>Status</th>
              <th>Sent At (UTC)</th>
            </tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
      <div id="notify-outbox-pager" class="pager-bar hidden"></div>

      <hr/>
      <div class="dpdp-erasure-box">
        <h3 data-i18n="dpdp_erase_h">Right to Erasure (India DPDP Act, 2023)</h3>
        <p class="muted" data-i18n="dpdp_erase_sub">Permanently erase your account, saved FD/RD portfolio, notification history, and planner preferences.</p>
        <form id="self-delete-form" class="nl-row" novalidate>
          <input id="self-delete-password" type="password" maxlength="128" required placeholder="Confirm current password" />
          <button type="submit" class="btn btn-secondary btn-sm" data-i18n="dpdp_erase_btn">Erase My Account</button>
        </form>
        <div id="self-delete-status" class="form-alert hidden" role="alert"></div>
      </div>
    </section>

    <section id="mfa-settings-panel" class="card hidden">
      <div class="card-header">
        <div>
          <h2>Two-Factor Authentication (Authenticator App / TOTP)</h2>
          <p id="mfa-status-text" class="muted" aria-live="polite">Protect your VaultStep account with a 6-digit TOTP authenticator app (Google Authenticator / Authy).</p>
        </div>
        <button id="btn-mfa-setup" type="button" class="btn btn-primary btn-sm">Setup Authenticator MFA</button>
        <button id="btn-mfa-disable" type="button" class="btn btn-secondary btn-sm hidden">Disable MFA</button>
      </div>
      <div id="mfa-setup-box" class="info-box hidden">
        <p>
          <strong>Step 1:</strong> Add this secret key to your Authenticator app:
          <code id="mfa-secret-code"></code>
          <button id="btn-mfa-copy" type="button" class="btn btn-secondary btn-sm">Copy Key</button>
        </p>
        <div class="input-row">
          <input id="mfa-verify-code" type="text" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" placeholder="Enter 6-digit code to verify" />
          <button id="btn-mfa-verify" type="button" class="btn btn-primary btn-sm">Verify &amp; Enable</button>
        </div>
        <div id="mfa-setup-error" class="field-error" role="alert"></div>
      </div>
      <div id="mfa-disable-box" class="info-box hidden">
        <p><strong>Confirm Disable MFA:</strong> Enter your current 6-digit authenticator code to disable two-factor authentication.</p>
        <div class="input-row">
          <input id="mfa-disable-code" type="text" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" placeholder="Current 6-digit code" />
          <button id="btn-mfa-disable-confirm" type="button" class="btn btn-primary btn-sm">Confirm Disable</button>
        </div>
        <div id="mfa-disable-error" class="field-error" role="alert"></div>
      </div>
    </section>

    <section id="superadmin-dashboard-panel" class="card hidden">
      <div class="card-header">
        <div>
          <h2 data-i18n="super_dash_h">SuperAdmin Platform &amp; User Activity Dashboard</h2>
          <p id="superadmin-dash-sub" class="muted">Loading platform summary &amp; per-user activity...</p>
        </div>
        <button id="btn-refresh-superadmin" type="button" class="btn btn-secondary btn-sm" data-i18n="btn_refresh_act">Refresh Activity</button>
      </div>
      <div id="superadmin-mfa-policy-bar" class="info-box">
        <strong>Platform MFA Policy:</strong>
        <select id="superadmin-mfa-policy" aria-label="Platform MFA Policy">
          <option value="off">Off (Disabled globally)</option>
          <option value="optional">Optional (Users can enable TOTP)</option>
          <option value="required">Required (Enforce TOTP for all users)</option>
        </select>
        <button id="btn-save-mfa-policy" type="button" class="btn btn-secondary btn-sm">Save MFA Policy</button>
        <span id="superadmin-mfa-status" class="muted" aria-live="polite"></span>
      </div>
      <div id="superadmin-kpi-grid" class="kpi-grid"></div>
      <h3 class="superadmin-sub-heading" data-i18n="super_user_h">User-Specific Activity Summary</h3>
      <div class="table-wrap">
        <table class="data-table" id="superadmin-activity-table">
          <thead>
            <tr>
              <th>User</th>
              <th>Role</th>
              <th>Status</th>
              <th>Deposits (₹ Total)</th>
              <th>Plans Run</th>
              <th>Alerts</th>
              <th>Feedback</th>
              <th>Last Activity</th>
            </tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
      <div id="superadmin-users-pager" class="pager-bar hidden"></div>
      <h3 class="superadmin-sub-heading" data-i18n="super_recent_h">Recent Platform Activity</h3>
      <div class="table-wrap">
        <table class="data-table" id="superadmin-recent-table">
          <thead>
            <tr>
              <th>Timestamp (UTC)</th>
              <th>User / Actor</th>
              <th>Action</th>
              <th>Summary</th>
            </tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
      <div id="superadmin-recent-pager" class="pager-bar hidden"></div>
    </section>

    <section id="admin-users-panel" class="card hidden">
      <div class="card-header">
        <div>
          <h2 data-i18n="admin_users_h">Admin User &amp; Role Management</h2>
          <p id="admin-guest-summary" class="muted">Loading user directory...</p>
          <p id="admin-invite-hint" class="muted hidden"></p>
        </div>
        <button id="btn-purge-dormant" type="button" class="btn btn-secondary btn-sm" data-i18n="btn_purge_dormant">Purge Dormant Guest Sessions</button>
      </div>
      <div id="admin-action-status" class="info-box hidden" aria-live="polite"></div>
      <div class="table-wrap">
        <table class="data-table" id="admin-users-table">
          <thead>
            <tr>
              <th>Username</th>
              <th>Display Name</th>
              <th>Role</th>
              <th>Deposits</th>
              <th>Status</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
      <div id="admin-users-pager" class="pager-bar hidden"></div>
    </section>
    """
    return _layout("/account", csrf_token, body)


def render_privacy_page(csrf_token: str) -> str:
    body = f"""
    <article class="card prose">
      <h1 data-i18n="priv_title">Privacy Policy (Aligned with India DPDP Act, 2023)</h1>
      <p class="muted">Effective Date: December 2026 • Data Fiduciary: {APP_NAME}</p>
      <h2 data-i18n="priv_h1">1. Data Minimization &amp; Optional Alert Contacts</h2>
      <p data-i18n="priv_p1">
        {APP_NAME} is designed as a privacy-first financial planning simulator. We do not collect
        Aadhaar numbers, PAN, or bank account credentials. During optional registration, you may optionally provide an
        email address and/or mobile number (WhatsApp / SMS) strictly for receiving
        FD/RD maturity reminders and triggered bank rate alerts.
      </p>
      <h2 data-i18n="priv_h2">2. Cookies &amp; Session Storage</h2>
      <ul>
        <li><strong>Essential Session Cookie ({APP_NAME}):</strong> A single HMAC-signed, <code>HttpOnly</code>, <code>SameSite=Lax</code> cookie keeps your planning requests, rate alerts, and learned preferences isolated to your browser.</li>
        <li><strong>Optional Usage Analytics:</strong> Recorded only when you click <em>Allow Analytics</em> in the consent banner.</li>
      </ul>
      <h2 data-i18n="priv_h3">3. Your Rights Under DPDP Act, 2023</h2>
      <p data-i18n="priv_p3">
        You may erase all planning history, alerts, and feedback stored for your session at any time using the
        Reset Session Data action on the planner or by contacting our Grievance Desk.
      </p>
      <h2 data-i18n="priv_h4">4. Grievance &amp; Contact</h2>
      <p>{escape_html(GRIEVANCE_OFFICER)}<br/>{escape_html(CONTACT_ADDRESS)}<br/>Email: <a href="mailto:{escape_html(CONTACT_EMAIL)}">{escape_html(CONTACT_EMAIL)}</a></p>
    </article>
    """
    return _layout("/privacy", csrf_token, body)


def render_terms_page(csrf_token: str) -> str:
    body = f"""
    <article class="card prose">
      <h1 data-i18n="terms_title">Terms, Conditions &amp; Regulatory Disclosures</h1>
      <p class="muted">Last Updated: December 2026</p>
      <h2 data-i18n="terms_h1">1. Educational &amp; Simulation Tool Only</h2>
      <p data-i18n="terms_p1">
        {APP_NAME} provides deterministic mathematical projections and macro-policy educational guidance. It is
        not a SEBI-registered Investment Adviser, RBI-licensed bank, or deposit broker. Always verify
        live slab rates, premature withdrawal penalties, and special tenure rules on official bank websites before booking.
      </p>
      <h2 data-i18n="terms_h2">2. Deposit Insurance (DICGC) &amp; Bank Selection</h2>
      <p data-i18n="terms_p2">
        Scheduled commercial bank and Small Finance Bank deposits in India are insured by the Deposit Insurance and
        Credit Guarantee Corporation (DICGC) up to ₹5,00,000 per depositor per bank (principal + interest combined).
      </p>
      <h2 data-i18n="terms_h3">3. Tax &amp; Section 194A TDS Assumptions</h2>
      <p data-i18n="terms_p3">
        Projections use user-selected income tax slabs and statutory Section 194A bank TDS thresholds
        (₹50,000/year for regular citizens; ₹1,00,000/year for senior citizens aged 60+). Consult a Chartered Accountant
        for personalized tax filing, Form 15G/15H eligibility, and cess/surcharge applicability.
      </p>
      <h2 data-i18n="terms_h4">4. Contact Information</h2>
      <p>{escape_html(CONTACT_ADDRESS)} • <a href="mailto:{escape_html(CONTACT_EMAIL)}">{escape_html(CONTACT_EMAIL)}</a></p>
    </article>
    """
    return _layout("/terms", csrf_token, body)


def render_thank_you_page(csrf_token: str, reason: str = "feedback") -> str:
    msg = (
        "Your interest rate alert is now active and linked to your session."
        if reason == "alert"
        else "Thank you for sharing feedback! Our adaptive preference engine has updated your profile for upcoming strategies."
    )
    body = f"""
    <section class="card prose center-card">
      <span class="pill">Confirmation Recorded</span>
      <h1 data-i18n="ty_title">Thank You!</h1>
      <p class="lead">{escape_html(msg)}</p>
      <div class="hero-cta-row center-row">
        <a href="/" class="btn btn-primary" data-i18n="btn_return_planner">Return to Strategy Planner</a>
        <a href="/rates" class="btn btn-secondary" data-i18n="btn_sim_rates">Simulate Rate Shifts &amp; Alerts</a>
      </div>
    </section>
    """
    return _layout("/thank-you", csrf_token, body)


def render_404_page(csrf_token: str, missing_path: str) -> str:
    body = f"""
    <section class="card prose center-card">
      <span class="pill">HTTP 404</span>
      <h1 data-i18n="err_404_title">Page Not Found</h1>
      <p class="lead">We could not find <code>{escape_html(missing_path)}</code> on {APP_NAME}.</p>
      <div class="hero-cta-row center-row">
        <a href="/" class="btn btn-primary" data-i18n="btn_go_planner">Go to FD/RD Planner</a>
        <a href="/rates" class="btn btn-secondary" data-i18n="btn_view_rates">View Bank Rate Matrix</a>
      </div>
    </section>
    """
    return _layout("/404", csrf_token, body)
