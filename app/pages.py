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
    "/plan": {
        "title": f"Plan My Money | {APP_NAME}",
        "description": "Step-by-step Indian FD & RD strategy wizard.",
    },
    "/portfolio": {
        "title": f"My Deposits: FD & RD Maturity Tracker | {APP_NAME}",
        "description": "Track your existing Indian bank FDs and RDs, receive 5-day and 1-month maturity alerts, check per-holder ₹5L DICGC safety, and get AI reinvestment strategies.",
    },
    "/equity": {
        "title": f"My Equity Holdings Analyzer | {APP_NAME}",
        "description": "Upload your broker holdings to see sector concentration, LTCG/STCG tax windows and what to watch. Educational analytics only, not investment advice.",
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
  <link rel="stylesheet" href="/static/styles.css?v=34" />
</head>
<body data-page="{escape_html(path)}">
  <div id="top-load-bar" class="top-load-bar{' is-active' if path in ('/', '/portfolio', '/equity', '/rates', '/account') else ''}" role="progressbar" aria-label="Loading page content" aria-hidden="true"></div>
  <a class="skip-link" href="#main-content">Skip to main content</a>
  <header class="site-header">
    <div class="container header-inner">
      <a class="brand" href="/">
        <img src="/favicon-32x32.png" alt="VaultStep emblem" width="28" height="28" />
        <span class="brand-name">{APP_NAME}</span>
      </a>
      <nav class="main-nav" aria-label="Primary navigation">
        <a href="/plan" data-i18n="nav_planner" class="{'active' if path in ('/', '/plan') else ''}">Plan</a>
        <a href="/portfolio" data-i18n="nav_portfolio" class="{'active' if path == '/portfolio' else ''}">Deposits</a>
        <a href="/equity" data-i18n="nav_equity" class="{'active' if path == '/equity' else ''}">Equity</a>
        <a href="/rates" data-i18n="nav_rates" class="{'active' if path == '/rates' else ''}">Rates</a>
        <a href="/account" data-i18n="nav_account" class="{'active' if path == '/account' else ''}">Account</a>
      </nav>
      <div class="settings-menu">
        <button id="btn-settings-menu" type="button" class="btn btn-secondary btn-sm" aria-haspopup="true" aria-expanded="false" aria-label="Language and theme settings">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.77 1.02 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>
        </button>
        <div id="settings-dropdown" class="settings-dropdown hidden" role="menu">
          <div class="lang-switch" role="group" aria-label="Language selector">
            <button type="button" class="lang-btn active" data-lang="en">EN</button>
            <button type="button" class="lang-btn" data-lang="hi">हिं</button>
            <button type="button" class="lang-btn" data-lang="kn">ಕ</button>
          </div>
          <button id="theme-toggle-btn" type="button" class="btn btn-secondary btn-sm" aria-label="Toggle dark or light theme">Toggle Theme</button>
        </div>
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
          <li><a href="/portfolio" data-i18n="foot_deposits">FD/RD tracker and maturity alerts</a></li>
          <li><a href="/equity" data-i18n="foot_equity">Equity holdings analyzer</a></li>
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

  <!-- DPDP Cookie & Analytics Consent Banner -->
  <div id="cookie-banner" class="cookie-banner hidden" role="dialog" aria-live="polite" aria-label="Cookie and analytics consent">
    <div class="cookie-inner">
      <p data-i18n="ck_text">We use one essential cookie. Allow privacy-safe analytics too?</p>
      <div class="cookie-actions">
        <button id="btn-cookie-essential" type="button" class="btn btn-secondary btn-sm" data-i18n="ck_essential">Essential only</button>
        <button id="btn-cookie-accept" type="button" class="btn btn-primary btn-sm" data-i18n="ck_accept">Allow analytics</button>
      </div>
    </div>
  </div>

  <!-- Global Floating Copilot, Drawer & Toast -->
  <button id="copilot-fab" type="button" class="copilot-fab" aria-haspopup="dialog" aria-controls="copilot-drawer" aria-label="Ask VaultStep">
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
    <span>Ask VaultStep</span>
  </button>
  <div id="copilot-drawer-backdrop" class="copilot-drawer-backdrop hidden" aria-hidden="true"></div>
  <aside id="copilot-drawer" class="copilot-drawer hidden" role="dialog" aria-modal="true" aria-label="Ask VaultStep">
    <div class="copilot-drawer-head">
      <h2 data-i18n="copilot_h">Ask VaultStep</h2>
      <button id="btn-close-copilot" type="button" class="btn btn-secondary btn-sm" aria-label="Close Copilot">✕</button>
    </div>
    <p class="muted" data-i18n="copilot_sub">Ask about your FDs, RDs, TDS, or equity bridge.</p>
    <div class="input-row" aria-label="Contextual prompts">
      <button type="button" class="btn btn-secondary btn-sm copilot-chip" data-cp="Should I break my 6.5% FD for an 8.2% FD?">Break vs Hold FD?</button>
      <button type="button" class="btn btn-secondary btn-sm copilot-chip" data-cp="Audit my FD/RD portfolio for DICGC ₹5L bank exposure and TDS risk">Audit DICGC &amp; TDS</button>
      <button type="button" class="btn btn-secondary btn-sm copilot-chip" data-cp="Compare my equity holdings vs FD returns">Equity vs FD Bridge</button>
    </div>
    <form id="copilot-form" class="nl-form" novalidate>
      <div class="nl-row">
        <input id="copilot-prompt" type="text" maxlength="450" placeholder="Ask about FD, RD, TDS, or DICGC..." aria-label="Ask VaultStep" />
        <button id="btn-copilot-ask" type="submit" class="btn btn-primary" data-i18n="copilot_btn">Ask</button>
      </div>
      <details class="guide-toggle">
        <summary>Advanced</summary>
        <div class="copilot-controls">
          <label class="muted"><input type="checkbox" id="copilot-live-search" disabled /> Ground with live RBI / NSE web search (SuperAdmin or BYOK)</label>
          <div id="byok-box" class="byok-box hidden">
            <div class="input-row">
              <input id="byok-gemini-key" type="password" maxlength="90" autocomplete="off" spellcheck="false" placeholder="Optional BYOK Gemini API key (sessionStorage only)" aria-label="Optional BYOK Gemini API key" />
              <button id="btn-clear-byok" type="button" class="btn btn-secondary btn-sm">Clear</button>
            </div>
          </div>
        </div>
      </details>
      <div id="copilot-error" class="field-error" role="alert"></div>
    </form>
    <div id="copilot-output" class="hidden" aria-live="polite"></div>
  </aside>
  <div id="toast-banner" class="toast-banner hidden" role="status" aria-live="polite"></div>

  <script src="/static/i18n.js?v=35" defer></script>
  <script src="/static/app.js?v=58" defer></script>
</body>
</html>"""


def render_home_page(csrf_token: str) -> str:
    body = """
    <section class="landing-hero">
      <div class="landing-copy">
        <h1 data-i18n="hero_title">Smart FD &amp; RD Wealth Planner</h1>
        <p class="lead" data-i18n="hero_lead">
          Turn your savings into a tax-aware, DICGC-safe Indian bank plan in 30 seconds.
        </p>
        <div class="landing-cta">
          <a href="/plan" class="btn btn-primary btn-lg">Plan my money</a>
        </div>
        <div class="trust-strip" aria-label="Safety and compliance highlights">
          <span>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>
            ₹5L DICGC Cap
          </span>
          <span>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>
            Sec 194A (now 393(1)) TDS Aware
          </span>
          <span>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="3" y="11" width="18" height="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>
            Private &amp; Zero Ads
          </span>
        </div>
      </div>
    </section>
    """
    return _layout("/", csrf_token, body)


def render_plan_wizard_page(csrf_token: str) -> str:
    lump_banks_html = _bank_checkboxes_html("tune_banks")
    body = f"""
    <section class="wizard-shell" aria-label="FD and RD Planning Wizard">
      <div class="wizard-progress-wrap">
        <div class="wizard-progress-bar" role="progressbar" aria-valuemin="1" aria-valuemax="4" aria-valuenow="1" aria-label="Planning progress">
          <div id="wizard-progress-fill" class="wizard-progress-fill"></div>
        </div>
        <div id="wizard-live-status" class="muted tabular-nums" aria-live="polite">Step 1 of 4 · Goal</div>
      </div>

      <!-- Step 1: Goal -->
      <section id="wiz-step-1" class="wizard-step card" data-step="1">
        <h1 tabindex="-1" class="wizard-h1" data-i18n="wiz_s1_h">What do you want your money to do?</h1>
        <div class="wizard-goal-grid" role="radiogroup" aria-label="Choose your financial goal">
          <button type="button" class="wizard-goal-card active" data-goal="income" aria-pressed="true">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M6 3h12M6 8h12M6 13l8.5 8M6 13h3a4 4 0 0 0 0-8"/></svg>
            <strong data-i18n="wiz_goal_income_t">Monthly income</strong>
            <span class="muted" data-i18n="wiz_goal_income_s">Steady monthly payout from a lump sum</span>
          </button>
          <button type="button" class="wizard-goal-card" data-goal="growth" aria-pressed="false">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><polyline points="23 6 13.5 15.5 8.5 10.5 1 18"/><polyline points="17 6 23 6 23 12"/></svg>
            <strong data-i18n="wiz_goal_growth_t">Grow my money</strong>
            <span class="muted" data-i18n="wiz_goal_growth_s">Compound quarterly for max maturity</span>
          </button>
          <button type="button" class="wizard-goal-card" data-goal="goals" aria-pressed="false">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>
            <strong data-i18n="wiz_goal_goals_t">Save for goals</strong>
            <span class="muted" data-i18n="wiz_goal_goals_s">Monthly savings + yearly step-up</span>
          </button>
        </div>
        <div class="wizard-actions">
          <button id="wiz-next-1" type="button" class="btn btn-primary btn-lg" data-i18n="wiz_continue">Continue</button>
          <button id="btn-open-nl-sheet" type="button" class="btn-link" data-i18n="wiz_describe">Describe it instead</button>
        </div>
      </section>

      <!-- Step 2: Amount -->
      <section id="wiz-step-2" class="wizard-step card hidden" data-step="2">
        <h1 tabindex="-1" class="wizard-h1" id="wiz-amt-title" data-i18n="wiz_s2_h">How much are you planning to invest?</h1>
        <div class="form-field">
          <div class="label-with-hint">
            <label for="wiz-amount-input" id="wiz-amt-label">Amount (₹)</label>
            <span id="wiz-amount-compact" class="hint-badge tabular-nums">₹10.0L</span>
          </div>
          <input id="wiz-amount-input" type="number" class="tabular-nums wizard-big-input" min="5000" max="100000000" step="5000" value="1000000" />
          <input id="wiz-amount-slider" type="range" min="50000" max="5000000" step="50000" value="1000000" aria-label="Amount slider" />
        </div>
        <div id="wiz-target-income-wrap" class="form-field">
          <div class="label-with-hint">
            <label for="wiz-target-income" data-i18n="plnt_target_inc">Target monthly income after tax (₹, optional)</label>
            <span id="wiz-income-hint" class="hint-badge tabular-nums" data-i18n="plnt_inc_auto">Auto: highest sustainable</span>
          </div>
          <input id="wiz-target-income" type="number" class="tabular-nums" min="0" max="10000000" step="500" placeholder="Auto: highest sustainable income" />
        </div>
        <div id="wiz-stepup-wrap" class="form-field hidden">
          <div class="label-with-hint">
            <label for="wiz-stepup-input" data-i18n="plnt_stepup_lbl">Yearly savings increment (%)</label>
            <span id="wiz-stepup-val" class="hint-badge tabular-nums">10%</span>
          </div>
          <input id="wiz-stepup-input" type="range" min="0" max="30" step="5" value="10" aria-label="Yearly increment percentage" />
        </div>
        <label class="senior-toggle">
          <input id="wiz-senior-toggle" type="checkbox" />
          <span data-i18n="wiz_senior">I'm 60 or older (+0.50% senior rate &amp; ₹1L TDS limit)</span>
        </label>
        <div class="wizard-actions">
          <button id="wiz-back-2" type="button" class="btn btn-secondary" data-i18n="wiz_back">Back</button>
          <button id="wiz-next-2" type="button" class="btn btn-primary btn-lg" data-i18n="wiz_continue">Continue</button>
        </div>
      </section>

      <!-- Step 3 (Goals): Your goals -->
      <section id="wiz-step-goals" class="wizard-step card hidden" data-step="goals">
        <h1 tabindex="-1" class="wizard-h1" data-i18n="plnx_goals_title">Your goals</h1>
        <div class="label-with-hint">
          <span class="muted" data-i18n="plnx_goals_sub">Start with one goal. Add up to two more, or remove any you don't need.</span>
          <button id="btn-add-goal" type="button" class="btn btn-secondary btn-sm" data-i18n="plnx_goal_add">+ Add goal</button>
        </div>
        <div class="tier-select-row" role="group" aria-label="Quick-add goal types">
          <button type="button" class="btn btn-secondary btn-sm goal-type-chip" data-gname="Travel" data-gamt="120000" data-gyrs="1" data-i18n="plnx_chip_travel">Travel</button>
          <button type="button" class="btn btn-secondary btn-sm goal-type-chip" data-gname="Jewellery" data-gamt="500000" data-gyrs="3" data-i18n="plnx_chip_jewellery">Jewellery</button>
          <button type="button" class="btn btn-secondary btn-sm goal-type-chip" data-gname="Gadgets" data-gamt="100000" data-gyrs="2" data-i18n="plnx_chip_gadgets">Gadgets</button>
          <button type="button" class="btn btn-secondary btn-sm goal-type-chip" data-gname="Education" data-gamt="300000" data-gyrs="3" data-i18n="plnx_chip_education">Education</button>
          <button type="button" class="btn btn-secondary btn-sm goal-type-chip" data-gname="Custom" data-gamt="150000" data-gyrs="2" data-i18n="plnx_chip_custom">Custom</button>
        </div>
        <div id="wiz-goals-list" class="checklist-grid">
          <div class="input-row wiz-goal-row">
            <input type="text" class="wg-name" value="Travel" placeholder="Goal name" aria-label="Goal name" />
            <input type="number" class="wg-amt tabular-nums" value="120000" min="5000" step="5000" placeholder="Cost ₹" aria-label="Goal cost" />
            <select class="wg-yrs" aria-label="Every N years">
              <option value="1" selected>Every 1Y</option>
              <option value="2">Every 2Y</option>
              <option value="3">Every 3Y</option>
              <option value="5">Every 5Y</option>
            </select>
            <button type="button" class="btn btn-secondary btn-sm wg-remove" aria-label="Remove goal">✕</button>
          </div>
        </div>
        <div id="wiz-goals-error" class="field-error" role="alert"></div>
        <div class="form-field">
          <button id="btn-goals-banks" type="button" class="btn btn-secondary btn-block">Banks: Best rates for you (auto) ›</button>
        </div>
        <div class="wizard-actions">
          <button id="wiz-back-goals" type="button" class="btn btn-secondary" data-i18n="plnt_back">Back</button>
          <button id="wiz-submit-goals" type="button" class="btn btn-primary btn-lg" data-i18n="plnt_see_plan">See my plan</button>
        </div>
      </section>

      <!-- Step 3: Duration -->
      <section id="wiz-step-3" class="wizard-step card hidden" data-step="3">
        <h1 tabindex="-1" class="wizard-h1" data-i18n="wiz_s3_h">For how long?</h1>
        <div class="segmented-group" role="radiogroup" aria-label="Duration">
          <button type="button" class="seg-btn" data-months="12">1Y</button>
          <button type="button" class="seg-btn" data-months="24">2Y</button>
          <button type="button" class="seg-btn active" data-months="36">3Y</button>
          <button type="button" class="seg-btn" data-months="60">5Y</button>
        </div>
        <div class="form-field">
          <label for="wiz-months-custom" data-i18n="plnt_custom_months">Or custom months (6–120)</label>
          <input id="wiz-months-custom" type="number" class="tabular-nums" min="6" max="120" value="36" />
        </div>
        <div class="form-field">
          <button id="btn-step3-banks" type="button" class="btn btn-secondary btn-block">Banks: Best rates for you (auto) ›</button>
        </div>
        <div class="wizard-actions">
          <button id="wiz-back-3" type="button" class="btn btn-secondary" data-i18n="wiz_back">Back</button>
          <button id="wiz-submit" type="button" class="btn btn-primary btn-lg" data-i18n="wiz_see_plan">See my plan</button>
        </div>
      </section>

      <!-- Step 4: Results -->
      <section id="wiz-step-4" class="wizard-step hidden" data-step="4">
        <div id="wiz-skeleton" class="card hidden" aria-hidden="true">
          <div class="skeleton-line skeleton-lg"></div>
          <div class="skeleton-line skeleton-md"></div>
          <div class="skeleton-line skeleton-chart"></div>
        </div>

        <div id="wiz-results-body" class="hidden">
          <div class="card hero-result-card">
            <h1 tabindex="-1" id="res-hero-number" class="hero-number tabular-nums">₹0</h1>
            <p id="res-hero-caption" class="muted"></p>
            <p id="res-plain-summary" class="plain-summary" role="note"></p>
            <p id="res-assumptions-line" class="assumptions-line muted">
              <span id="res-assumptions-text">20% tax · Standard · Neutral RBI · Auto banks</span>
              <button id="btn-tune-inline" type="button" class="btn-link" data-i18n="plnt_tune_inline">Tune</button>
            </p>
            <p id="res-choices-changed" class="muted"></p>
            <p class="muted disclaimer-line">
              <span data-i18n="plnt_disclaimer">Educational estimate, not investment advice</span>
              <button type="button" class="info-trigger" data-info="disclaimer" aria-label="About this estimate">ⓘ</button>
            </p>
          </div>

          <div id="res-how" class="card hidden">
            <h2 data-i18n="plnt_how_title">How this reaches your goal</h2>
            <div id="res-how-body" class="how-body"></div>
          </div>

          <div id="res-error-card" class="card hidden" role="alert">
            <strong id="res-error-title" data-i18n="plnt_err_title">Unable to generate plan</strong>
            <p id="res-error-msg" class="muted"></p>
            <button id="btn-reset-filters" type="button" class="btn btn-secondary btn-sm" data-i18n="plnt_reset">Reset filters &amp; retry</button>
          </div>

          <div id="res-visuals-lump" class="visuals-grid">
            <div class="card">
              <div class="card-header">
                <h2><span data-i18n="plnt_where">Where your money goes</span> <button type="button" class="info-trigger" data-info="dicgc" aria-label="DICGC ₹5L cap info">ⓘ</button></h2>
                <p id="res-where-sub" class="muted"></p>
              </div>
              <div id="res-donut-chart" class="chart-wrap"></div>
            </div>
            <div class="card">
              <div class="card-header">
                <h2><span data-i18n="plnt_when">When you get it back</span> <button type="button" class="info-trigger" data-info="compounding" aria-label="Quarterly compounding info">ⓘ</button></h2>
                <p id="res-when-sub" class="muted"></p>
              </div>
              <div id="res-ladder-chart" class="chart-wrap"></div>
            </div>
          </div>

          <div id="res-visuals-goals" class="card hidden">
            <div class="card-header">
              <h2 data-i18n="plnt_chart_goal">Monthly deposit vs goal cost</h2>
            </div>
            <div id="res-stepup-chart" class="chart-wrap"></div>
          </div>

          <div class="card">
            <h2 data-i18n="plnt_next">Do this next</h2>
            <div id="res-checklist" class="checklist-grid"></div>
          </div>

          <details class="guide-toggle">
            <summary><span data-i18n="plnt_math">Show the math</span> <button type="button" class="info-trigger" data-info="tds" aria-label="TDS 194A info">ⓘ</button></summary>
            <div id="res-math-panel" class="muted"></div>
          </details>
        </div>

        <div class="sticky-action-bar">
          <button id="btn-wiz-save" type="button" class="btn btn-primary" data-i18n="plnt_save">Save plan</button>
          <button id="btn-wiz-tune" type="button" class="btn btn-secondary" data-i18n="plnt_tune">Tune</button>
          <button id="btn-wiz-restart" type="button" class="btn-link btn-danger-link" data-i18n="plnt_restart">Start over</button>
          <span id="restart-confirm-bar" class="hidden">
            <button id="btn-wiz-restart-yes" type="button" class="btn btn-secondary btn-sm" data-i18n="plnt_confirm">Confirm</button>
            <button id="btn-wiz-restart-no" type="button" class="btn-link btn-sm" data-i18n="plnt_cancel">Cancel</button>
          </span>
        </div>
      </section>
    </section>

    <!-- Describe It Instead Sheet -->
    <div id="nl-sheet-backdrop" class="sheet-backdrop hidden" aria-hidden="true"></div>
    <div id="nl-sheet" class="bottom-sheet hidden" role="dialog" aria-modal="true" aria-label="Describe your goal">
      <div class="sheet-head">
        <h2 data-i18n="plnx_title">Describe your goal</h2>
        <button id="btn-close-nl-sheet" type="button" class="btn btn-secondary btn-sm" aria-label="Close">✕</button>
      </div>
      <form id="wiz-nl-form" novalidate>
        <div id="nl-compose">
          <textarea id="wiz-nl-input" rows="3" maxlength="350" data-i18n-placeholder="plnx_hint" placeholder="e.g. Invest ₹10 lakh for 3 years for monthly income" aria-describedby="wiz-nl-error nl-voice-note"></textarea>
          <div class="nl-tools">
            <button id="btn-nl-mic" type="button" class="btn btn-secondary btn-sm hidden" aria-pressed="false" data-i18n="plnx_mic">Speak</button>
            <span id="nl-voice-status" class="muted" role="status" aria-live="polite"></span>
          </div>
          <p id="nl-voice-note" class="muted nl-note hidden" data-i18n="plnx_voice_note">Voice uses your browser's speech service, which may send audio to its provider. VaultStep does not store audio. You can edit the text before anything is built.</p>
          <p class="muted nl-note" data-i18n="plnx_privacy_note">Please don't type PAN, Aadhaar, account numbers or passwords.</p>
          <div id="wiz-nl-error" class="field-error" role="alert"></div>
          <button id="btn-nl-check" type="submit" class="btn btn-primary btn-block" data-i18n="plnx_check">Check my request</button>
        </div>
        <div id="nl-understood" class="hidden" aria-live="polite">
          <h3 class="nl-u-title" data-i18n="plnx_understood">Here is what I understood</h3>
          <dl id="nl-u-list" class="nl-u-list"></dl>
          <p class="muted nl-note" data-i18n="plnx_assumed_note">Items marked "assumed" were not in your words. Edit your words if any are wrong.</p>
          <div class="nl-u-actions">
            <button id="btn-nl-edit" type="button" class="btn btn-secondary" data-i18n="plnx_edit">Edit my words</button>
            <button id="btn-nl-build" type="button" class="btn btn-primary" data-i18n="plnx_build">Build this plan</button>
          </div>
        </div>
      </form>
    </div>

    <!-- Tune Plan Sheet -->
    <div id="tune-sheet-backdrop" class="sheet-backdrop hidden" aria-hidden="true"></div>
    <div id="tune-sheet" class="bottom-sheet hidden" role="dialog" aria-modal="true" aria-label="Tune plan assumptions">
      <div class="sheet-head">
        <h2 data-i18n="plnt_tune_title">Tune plan</h2>
        <button id="btn-close-tune-sheet" type="button" class="btn btn-secondary btn-sm" aria-label="Close">✕</button>
      </div>
      <div class="form-field">
        <label for="tune-tax" data-i18n="plnt_tax_lbl">Tax bracket (%)</label>
        <select id="tune-tax">
          <option value="0" data-i18n="plnt_tax_zero">0% (Exempt)</option>
          <option value="5">5%</option>
          <option value="10">10%</option>
          <option value="20" selected>20%</option>
          <option value="30">30%</option>
        </select>
      </div>
      <div class="form-field">
        <label for="tune-policy" data-i18n="plnt_rbi_lbl">RBI rate outlook</label>
        <select id="tune-policy">
          <option value="NEUTRAL" selected data-i18n="plnt_rbi_neutral">Neutral</option>
          <option value="RATE_CUT_EXPECTED" data-i18n="plnt_rbi_cut">Rate cut expected</option>
          <option value="RATE_HIKE_EXPECTED" data-i18n="plnt_rbi_hike">Rate hike expected</option>
        </select>
      </div>
      <div class="form-field">
        <label for="bank-search-input">Filter Banks (optional)</label>
        <div class="tier-select-row" role="group" aria-label="Bank presets">
          <button type="button" class="btn btn-secondary btn-sm bank-preset-btn" data-bpreset="safest">Safest (PSU)</button>
          <button type="button" class="btn btn-secondary btn-sm bank-preset-btn" data-bpreset="balanced">Balanced</button>
          <button type="button" class="btn btn-secondary btn-sm bank-preset-btn" data-bpreset="best">Best rates</button>
        </div>
        <input id="bank-search-input" type="search" placeholder="Search banks (e.g. sbi, hd, bob, sfb)..." aria-label="Search banks" />
        <div id="bank-search-live" class="muted" aria-live="polite"></div>
        <div id="bank-selected-chips" class="input-row"></div>
        <div id="bank-dicgc-warn" class="field-error hidden" role="alert"></div>
        <div class="tier-select-row">
          <button type="button" class="btn btn-secondary btn-sm tune-tier-all" data-tier="PSU">All PSU</button>
          <button type="button" class="btn btn-secondary btn-sm tune-tier-all" data-tier="PRIVATE">All Private</button>
          <button type="button" class="btn btn-secondary btn-sm tune-tier-all" data-tier="SFB">All SFB</button>
        </div>
        <div class="bank-grid">{lump_banks_html}</div>
      </div>
      <div class="input-row">
        <button id="btn-reset-tune" type="button" class="btn btn-secondary">Reset</button>
        <button id="btn-apply-tune" type="button" class="btn btn-primary">Done</button>
      </div>
    </div>

    <!-- Info Sheet -->
    <div id="info-sheet-backdrop" class="sheet-backdrop hidden" aria-hidden="true"></div>
    <div id="info-sheet" class="bottom-sheet hidden" role="dialog" aria-modal="true" aria-label="Financial rule details">
      <div class="sheet-head">
        <h2 id="info-sheet-title">Details</h2>
        <button id="btn-close-info-sheet" type="button" class="btn btn-secondary btn-sm" aria-label="Close">✕</button>
      </div>
      <p id="info-sheet-body" class="muted"></p>
    </div>
    """
    return _layout("/plan", csrf_token, body)



def render_rates_page(csrf_token: str) -> str:
    sim_bank_options = _bank_options_html(use_short=True)
    body = f"""
    <section class="page-header">
      <h1 data-i18n="rx_title">Bank FD and RD rates</h1>
      <p class="muted" data-i18n="rx_sub">Compare banks side by side. The best rate in each column is marked.</p>
    </section>

    <section class="rt-controls" aria-label="Rate filters">
      <div class="seg" role="group" aria-label="Deposit type" data-seg="kind">
        <button type="button" class="seg-btn active" data-val="fd" aria-pressed="true" data-i18n="rx_kind_fd">Fixed deposit</button>
        <button type="button" class="seg-btn" data-val="rd" aria-pressed="false" data-i18n="rx_kind_rd">Recurring deposit</button>
      </div>
      <div class="seg" role="group" aria-label="Who is investing" data-seg="who">
        <button type="button" class="seg-btn active" data-val="reg" aria-pressed="true" data-i18n="rx_who_reg">Regular</button>
        <button type="button" class="seg-btn" data-val="sen" aria-pressed="false" data-i18n="rx_who_sen">Senior citizen (60+)</button>
      </div>
      <div class="seg" role="group" aria-label="Bank type" data-seg="tier">
        <button type="button" class="seg-btn active" data-val="" aria-pressed="true" data-i18n="rx_tier_all">All banks</button>
        <button type="button" class="seg-btn" data-val="PSU" aria-pressed="false" data-i18n="rx_tier_psu">Public sector</button>
        <button type="button" class="seg-btn" data-val="PRIVATE" aria-pressed="false" data-i18n="rx_tier_pvt">Private</button>
        <button type="button" class="seg-btn" data-val="SFB" aria-pressed="false" data-i18n="rx_tier_sfb">Small finance</button>
      </div>
    </section>

    <section class="card rt-card">
      <div id="rt-preview-badge" class="rt-preview-bar hidden" role="status">
        <span id="rt-preview-text"></span>
        <button id="rt-preview-clear" type="button" class="btn btn-link btn-sm" data-i18n="rx_prev_reset">Clear preview</button>
      </div>
      <div class="table-wrap rt-wrap">
        <table class="data-table rt-table" id="rates-table">
          <thead>
            <tr>
              <th scope="col" data-i18n="rx_col_bank">Bank</th>
              <th scope="col" data-i18n="rx_t6">6 months</th>
              <th scope="col" data-i18n="rx_t12">1 year</th>
              <th scope="col" data-i18n="rx_t24">2 years</th>
              <th scope="col" data-i18n="rx_t36">3 years</th>
              <th scope="col" data-i18n="rx_t60">5 years</th>
            </tr>
          </thead>
          <tbody>
            <tr><td colspan="6" class="muted" data-i18n="rx_loading">Loading rates...</td></tr>
          </tbody>
        </table>
      </div>
      <p class="muted rt-foot"><span class="best-key" aria-hidden="true"></span> <span data-i18n="rx_best_note">Best rate in the column</span> &middot; <span id="rt-updated"></span></p>
      <details id="rt-special" class="rt-special hidden">
        <summary data-i18n="rx_special_h">Special-tenure offers</summary>
        <ul id="rt-special-list" class="rail-list"></ul>
      </details>
    </section>

    <section class="rt-lower">
      <div class="card rt-preview">
        <h2 data-i18n="rx_prev_h">Preview a rate change</h2>
        <p class="muted" data-i18n="rx_prev_sub">See how the table looks if a bank moves its rates. Nothing is saved and nobody is notified.</p>
        <form id="simulate-rate-form" class="sim-form">
          <label class="sr-only" for="sim-bank" data-i18n="rx_prev_bank">Bank</label>
          <select id="sim-bank" name="bank_id">
{sim_bank_options}
          </select>
          <label class="sr-only" for="sim-delta" data-i18n="rx_prev_move">Change</label>
          <select id="sim-delta" name="delta_bps">
            <option value="25">+25 bps (+0.25%)</option>
            <option value="50">+50 bps (+0.50%)</option>
            <option value="-25">-25 bps (-0.25%)</option>
            <option value="-50">-50 bps (-0.50%)</option>
          </select>
          <button type="submit" class="btn btn-primary btn-sm" data-i18n="rx_prev_btn">Preview</button>
        </form>
        <p id="sim-status" class="info-box hidden" aria-live="polite"></p>
      </div>

      <div id="admin-rate-box" class="card rt-admin hidden">
        <h2 data-i18n="rx_adm_h">Publish a rate change (admin)</h2>
        <p class="muted" data-i18n="rx_adm_warn">This changes official rates for every user and sends their alerts.</p>
        <form id="admin-rate-form" class="sim-form">
          <label class="sr-only" for="adm-bank" data-i18n="rx_prev_bank">Bank</label>
          <select id="adm-bank" name="bank_id">
{sim_bank_options}
          </select>
          <label class="sr-only" for="adm-delta" data-i18n="rx_prev_move">Change</label>
          <select id="adm-delta" name="delta_bps">
            <option value="25">+25 bps (+0.25%)</option>
            <option value="50">+50 bps (+0.50%)</option>
            <option value="-25">-25 bps (-0.25%)</option>
            <option value="-50">-50 bps (-0.50%)</option>
          </select>
          <label class="checkline"><input id="adm-confirm" type="checkbox" /> <span data-i18n="rx_adm_confirm">I understand this is published for everyone</span></label>
          <button id="adm-publish" type="submit" class="btn btn-danger btn-sm" disabled data-i18n="rx_adm_btn">Publish</button>
        </form>
        <p id="adm-status" class="info-box hidden" aria-live="polite"></p>
      </div>
    </section>
    """
    return _layout("/rates", csrf_token, body)


def render_portfolio_page(csrf_token: str) -> str:
    dep_bank_options = _bank_options_html(use_short=False)
    body = f"""
    <section class="page-header port-head">
      <div>
        <h1 data-i18n="port_title">My deposits</h1>
        <p class="muted" data-i18n="port_sub">Track deposits across family members, get alerted 1 month &amp; 5 days before maturity, and see what to do with the money.</p>
      </div>
      <div class="port-head-actions">
        <button id="btn-open-add-dep" type="button" class="btn btn-primary" data-i18n="dep_add">Add deposit</button>
        <button id="btn-load-sample-portfolio" type="button" class="btn btn-link btn-sm" data-i18n="btn_sample_port">Load sample family deposits</button>
      </div>
    </section>

    <section id="port-hero-card" class="port-summary">
      <div class="ps-item">
        <span class="ps-label" data-i18n="dep_maturity_value">Maturity value</span>
        <strong id="port-hero-number" class="ps-value tabular-nums">&#8377;&mdash;</strong>
        <span id="port-hero-caption" class="ps-note muted" data-i18n="dep_loading">Loading your deposits...</span>
      </div>
      <div class="ps-item">
        <span class="ps-label" data-i18n="dep_next">Next to mature</span>
        <strong id="port-next" class="ps-value">&mdash;</strong>
        <span id="port-next-note" class="ps-note muted"></span>
      </div>
      <div class="ps-item">
        <span class="ps-label" data-i18n="dep_needs_action">Needs action</span>
        <strong id="port-action" class="ps-value tabular-nums">&mdash;</strong>
        <span id="port-action-note" class="ps-note muted"></span>
      </div>
    </section>

    <section id="port-runway" class="port-runway hidden"></section>

    <section id="panel-port-fdrd" class="port-layout">
      <div class="port-main">
        <div class="port-list-head">
          <h2 data-i18n="port_list_h">Deposits, soonest first</h2>
        </div>
        <div id="portfolio-list" class="dep-list">
          <p class="muted loading-inline"><span class="spinner" aria-hidden="true"></span> <span data-i18n="dep_loading">Loading your deposits...</span></p>
        </div>
        <div id="portfolio-pager" class="pager-bar hidden"></div>
      </div>

      <aside class="port-rail">
        <section id="portfolio-alerts-banner" class="rail-block hidden" aria-live="polite"></section>
        <section class="rail-block">
          <h3 class="rail-h" data-i18n="dep_insurance_h">Deposit insurance</h3>
          <div id="portfolio-dicgc-box"></div>
        </section>
        <section class="rail-block">
          <label class="rail-h" for="port-policy-select" data-i18n="dep_outlook_h">Rate outlook for rollover ideas</label>
          <select id="port-policy-select">
            <option value="RATE_CUT_EXPECTED" selected data-i18n="dep_out_cut">Rate cut expected</option>
            <option value="HOLD_NEUTRAL" data-i18n="dep_out_hold">Rates on hold</option>
            <option value="RATE_HIKE_EXPECTED" data-i18n="dep_out_hike">Rate hike expected</option>
          </select>
        </section>
        <section class="rail-block">
          <h3 class="rail-h" data-i18n="dep_shares_h">Own shares as well?</h3>
          <p class="muted rail-fine" data-i18n="dep_shares_p">See concentration, tax windows and what to watch in your stock holdings.</p>
          <a class="btn btn-secondary btn-sm" href="/equity" data-i18n="dep_shares_btn">Open equity analyzer</a>
        </section>
        <div id="portfolio-summary-kpis" class="hidden"></div>
      </aside>
    </section>

    <dialog id="add-dep-dialog" class="dep-dialog" aria-labelledby="add-dep-title">
      <div class="dep-dialog-head">
        <h2 id="add-dep-title" data-i18n="dep_dialog_h">Add a deposit</h2>
        <button id="btn-close-add-dep" type="button" class="btn btn-secondary btn-sm" data-i18n="dep_close">Close</button>
      </div>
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
          <button id="btn-portfolio-submit" type="submit" class="btn btn-primary btn-block" data-i18n="btn_save_dep">Save deposit</button>
        </form>
    </dialog>

    """
    return _layout("/portfolio", csrf_token, body)


def render_equity_page(csrf_token: str) -> str:
    body = """
    <section class="page-header port-head">
      <div>
        <h1 data-i18n="eq_title">My equity</h1>
        <p class="muted" data-i18n="eq_sub">See where your stock holdings are concentrated and what is worth a look.</p>
      </div>
      <div class="port-head-actions">
        <button id="btn-open-upload-eq" type="button" class="btn btn-primary" data-i18n="eq_upload">Upload holdings</button>
        <button id="btn-load-sample-equity" type="button" class="btn btn-link btn-sm" data-i18n="eq_btn_sample">Load sample portfolio</button>
      </div>
    </section>

    <details class="eq-notice">
      <summary><span data-i18n="eq_notice_short">Educational analytics, not investment advice.</span> <span class="eq-notice-more" data-i18n="eq_notice_more">Read more</span></summary>
      <p data-i18n="eq_notice_full">VaultStep is not a SEBI-registered Investment Adviser or Research Analyst. Concentration flags, LTCG/STCG tax windows, earnings watchpoints and profit-to-FD ideas are AI-assisted and educational. They are not buy or sell recommendations or price predictions.</p>
    </details>

    <details id="equity-abnormal-banner" class="eq-alert hidden" role="alert"></details>

    <section id="equity-kpis" class="port-summary hidden"></section>

    <section id="equity-sectors" class="eq-sectors hidden"></section>

    <section id="equity-empty" class="dep-list dep-empty">
      <p><strong data-i18n="eq_empty_h">No equity holdings yet.</strong></p>
      <p class="muted" data-i18n="eq_empty_p">Upload a .xlsx or .csv export from your broker (PAN and Aadhaar numbers are removed automatically), or load a sample to look around.</p>
      <div class="port-head-actions eq-empty-actions">
        <button type="button" class="btn btn-primary" data-open-upload data-i18n="eq_upload">Upload holdings</button>
      </div>
    </section>

    <section id="equity-layout" class="port-layout hidden">
      <div class="port-main">
        <div class="port-list-head"><h2 data-i18n="eq_holdings_h">Holdings, largest first</h2></div>
        <div id="equity-holdings" class="dep-list"></div>
        <div id="equity-copilot-box" class="hidden" aria-live="polite"></div>
      </div>

      <aside class="port-rail">
        <div id="equity-insights"></div>
        <details class="rail-block rail-fold">
          <summary class="rail-h" data-i18n="eq_monitor_h">Monitoring and data</summary>
          <label class="rail-check"><input type="checkbox" id="equity-auto-monitor" checked /> <span data-i18n="eq_scan">Scan for unusual moves every 60 seconds</span></label>
          <label class="rail-check"><input type="checkbox" id="equity-live-search" disabled /> <span data-i18n="eq_live">Include live NSE disclosures (SuperAdmin only)</span></label>
          <div class="rail-actions">
            <button id="btn-equity-ask-only" type="button" class="btn btn-secondary btn-sm" data-i18n="eq_rerun">Re-run goal check</button>
            <button id="btn-clear-equity" type="button" class="btn btn-link btn-sm" data-i18n="eq_clear">Clear equity data</button>
          </div>
        </details>
      </aside>
    </section>

    <dialog id="upload-eq-dialog" class="dep-dialog" aria-labelledby="upload-eq-title">
      <div class="dep-dialog-head">
        <h2 id="upload-eq-title" data-i18n="eq_upload">Upload holdings</h2>
        <button id="btn-close-upload-eq" type="button" class="btn btn-secondary btn-sm" data-i18n="dep_close">Close</button>
      </div>
      <form id="equity-upload-form" class="mode-form" novalidate>
        <div class="form-field">
          <label for="equity-file" data-i18n="eq_file_lbl">Broker holdings file (.xlsx, .csv or .xls, up to 512 KB)</label>
          <input id="equity-file" type="file" accept=".xlsx,.csv,.xls,.txt" />
        </div>
        <div class="form-field">
          <label for="equity-goal" data-i18n="eq_goal_lbl">What should we check?</label>
          <input id="equity-goal" type="text" maxlength="240" value="Monitor my equity portfolio for concentration, earnings risks, STCG/LTCG tax, and safe FD profit-sweep ideas." />
        </div>
        <div id="equity-error" class="form-alert hidden" role="alert"></div>
        <button id="btn-equity-analyze" type="submit" class="btn btn-primary btn-block" data-i18n="eq_btn_analyze">Upload and analyze</button>
      </form>
    </dialog>
    """
    return _layout("/equity", csrf_token, body)


def render_account_page(csrf_token: str) -> str:
    body = """
    <section class="page-header">
      <h1 data-i18n="acc_title">Your account</h1>
      <p class="muted" data-i18n="acc_sub">Guest planning works without signing in. Create an optional profile to sync deposits across sessions or enable Senior Citizen / Rate Admin capabilities.</p>
    </section>

    <section id="account-status-card" class="card info-box">
      <span class="loading-inline"><span class="spinner" aria-hidden="true"></span> Loading current session identity...</span>
    </section>

    <nav id="acc-tabs" class="acc-tabs hidden" role="tablist" aria-label="Account sections"></nav>
    <div class="acc-panels">
    <section id="acc-auth" class="acc-auth" data-tab="account">
      <div id="acc-card-google" class="card hidden">
        <h2 data-i18n="acc4_g_h">Sign in to VaultStep</h2>
        <p class="muted" data-i18n="acc4_g_sub">Sign in with your Google account. New accounts are reviewed by the owner before they can save deposits and alerts.</p>
        <div id="signin-error" class="form-alert hidden" role="alert"></div>
        <a id="btn-google" class="btn btn-primary btn-block" href="/auth/google/start" data-i18n="acc4_g_btn">Continue with Google</a>
        <p class="muted acc-fine" data-i18n="acc4_g_note">We receive only your name and verified email from Google, never your password.</p>
      </div>
      <div id="acc-card-consent" class="card hidden">
        <h2 data-i18n="acc4_c_h">Finish setting up</h2>
        <p id="consent-email" class="muted"></p>
        <form id="consent-form" class="mode-form" novalidate>
          <div class="form-field">
            <label for="cn_name" data-i18n="acc4_c_name">Your name</label>
            <input id="cn_name" type="text" maxlength="60" autocomplete="name" required />
            <span class="field-error" data-err="display_name"></span>
          </div>
          <div class="form-field">
            <label for="cn_lang" data-i18n="acc4_c_lang">Language</label>
            <select id="cn_lang"><option value="en">English</option><option value="hi">हिन्दी</option><option value="kn">ಕನ್ನಡ</option></select>
          </div>
          <div class="form-field">
            <label for="cn_slab" data-i18n="acc4_c_slab">Income tax slab</label>
            <select id="cn_slab">
              <option value="" data-i18n="acc4_c_slab_none">Not sure yet</option>
              <option value="0">0%</option><option value="5">5%</option><option value="10">10%</option><option value="20">20%</option><option value="30">30%</option>
            </select>
          </div>
          <div class="form-field">
            <label for="cn_phone" data-i18n="acc4_c_phone">Mobile number (optional)</label>
            <input id="cn_phone" type="tel" maxlength="20" autocomplete="tel" />
            <span class="field-error" data-err="phone"></span>
          </div>
          <label class="senior-toggle"><input id="cn_senior" type="checkbox" /> <span data-i18n="acc2_role_senior">I am 60 or older (senior rates and the ₹1 lakh TDS limit)</span></label>
          <label class="senior-toggle"><input id="cn_consent" type="checkbox" /> <span data-i18n="acc4_c_consent">I agree to the Privacy Notice. VaultStep stores my name, email, preferences and the deposits I add, only to run this service. I can download or erase this data at any time.</span></label>
          <span class="field-error" data-err="consent"></span>
          <div id="consent-form-error" class="form-alert hidden" role="alert"></div>
          <button type="submit" class="btn btn-accent btn-block" data-i18n="acc4_c_btn">Accept and continue</button>
        </form>
      </div>
      <div id="acc-card-waiting" class="card hidden">
        <h2 id="waiting-h"></h2>
        <p id="waiting-sub" class="muted"></p>
        <div class="ev-row">
          <button id="btn-waiting-signout" type="button" class="btn btn-secondary btn-sm" data-i18n="acc2_signout">Sign out</button>
        </div>
      </div>
      <details id="acc-erase-pending" class="acc-more hidden">
        <summary data-i18n="acc4_w_erase_h">Delete my data</summary>
        <div class="ev-row">
          <input id="erase-confirm-email" type="email" maxlength="120" autocomplete="off" aria-label="Email" data-i18n-placeholder="acc4_w_erase_ph" placeholder="Type your email to confirm" />
          <button id="btn-erase-pending" type="button" class="btn btn-secondary btn-sm" data-i18n="acc4_w_erase_btn">Delete</button>
        </div>
        <div id="erase-pending-msg" class="muted" aria-live="polite"></div>
      </details>
      <div id="acc-card-login" class="card">
        <h2 data-i18n="acc_login_h">Sign In</h2>
        <form id="login-form" class="mode-form" novalidate>
          <div class="form-field">
            <label for="login_username" data-i18n="acc_lbl_user">Username</label>
            <input id="login_username" type="text" maxlength="32" required placeholder="e.g. sachin_saver" data-i18n-placeholder="acc2_ph_user" />
            <span class="field-error" data-err="username"></span>
          </div>
          <div class="form-field">
            <label for="login_password" data-i18n="acc_lbl_pass">Password</label>
            <input id="login_password" type="password" maxlength="128" required />
            <span class="field-error" data-err="password"></span>
          </div>
          <div id="login-totp-row" class="form-field hidden">
            <label for="login_totp_code" data-i18n="acc2_totp_lbl">6-Digit Authenticator Code (MFA)</label>
            <input id="login_totp_code" type="text" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" placeholder="123456" data-i18n-placeholder="acc2_ph_123" />
          </div>
          <div id="login-form-error" class="form-alert hidden" role="alert"></div>
          <button type="submit" class="btn btn-primary btn-block" data-i18n="acc_btn_signin">Sign In</button>
          <button id="btn-passkey-login" type="button" class="btn btn-secondary btn-block" data-i18n="acc2_passkey_login">Sign in with Passkey / Fingerprint</button>
        </form>
        <p class="acc-switch"><span data-i18n="acc2_new_here">New to VaultStep?</span> <button type="button" class="btn-link" data-acc-switch="register" data-i18n="acc2_make_account">Create an account</button></p>
      </div>

      <div id="acc-card-register" class="card acc-off">
        <h2 data-i18n="acc2_reg_h">Create your account</h2>
        <form id="register-form" class="mode-form" novalidate>
          <div class="form-field">
            <label for="reg_username" data-i18n="acc_lbl_user">Username</label>
            <input id="reg_username" type="text" maxlength="32" required placeholder="3–32 chars (letters, numbers, ., _)" data-i18n-placeholder="acc2_ph_reguser" />
            <span class="field-error" data-err="username"></span>
          </div>
          <div class="form-field">
            <label for="reg_display" data-i18n="acc_lbl_display">Display Name</label>
            <input id="reg_display" type="text" maxlength="60" placeholder="e.g. Sachin Sharma" data-i18n-placeholder="acc2_ph_display" />
          </div>
          <details class="acc-more">
            <summary data-i18n="acc2_more">Optional: alerts and profile</summary>
          <div class="form-grid-2">
            <div class="form-field">
              <label for="reg_email" data-i18n="acc_lbl_email_opt">Email (Optional — for Alerts)</label>
              <input id="reg_email" type="email" maxlength="120" placeholder="e.g. sachin@example.com" data-i18n-placeholder="acc2_ph_email" />
              <span class="field-error" data-err="email"></span>
            </div>
            <div class="form-field">
              <label for="reg_phone" data-i18n="acc_lbl_phone_opt">WhatsApp / SMS Number (Optional)</label>
              <input id="reg_phone" type="tel" maxlength="20" placeholder="e.g. 9876543210 or +919876543210" data-i18n-placeholder="acc2_ph_phone" />
              <span class="field-error" data-err="phone"></span>
            </div>
          </div>
          <div class="form-field">
            <label for="reg_notify_channel" data-i18n="acc_lbl_notify_chan">Alert Delivery Channel (5D / 1M Maturity &amp; Rate Alerts)</label>
            <select id="reg_notify_channel">
              <option value="" selected data-i18n="acc2_ch_auto">Auto (Email / WhatsApp / SMS if entered, else In-App)</option>
              <option value="ALL" data-i18n="acc2_ch_all">All Configured Channels (Email + WhatsApp + SMS)</option>
              <option value="EMAIL" data-i18n="acc2_ch_email">Email Only</option>
              <option value="WHATSAPP" data-i18n="acc2_ch_wa">WhatsApp Only</option>
              <option value="SMS" data-i18n="acc2_ch_sms">SMS Text Only</option>
              <option value="IN_APP" data-i18n="acc2_ch_app">In-App Alerts Only</option>
            </select>
            <span class="field-error" data-err="notify_channel"></span>
          </div>
          <input type="hidden" id="reg_role" value="USER" />
          <div class="form-field">
            <label class="senior-toggle"><input id="reg_senior" type="checkbox" /> <span data-i18n="acc2_role_senior">I am 60 or older (senior rates and the ₹1 lakh TDS limit)</span></label>
          </div>
          </details>
          <div id="reg_bootstrap_hint" class="info-box hidden"></div>
          <div id="reg_admin_code_box" class="form-field hidden">
            <label for="reg_admin_code" data-i18n="acc_lbl_invite">Admin Invite Code</label>
            <input id="reg_admin_code" type="password" maxlength="100" placeholder="Enter admin invite code" data-i18n-placeholder="acc2_ph_invite" />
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
        <p class="acc-switch"><span data-i18n="acc2_have_account">Already have an account?</span> <button type="button" class="btn-link" data-acc-switch="login" data-i18n="acc_btn_signin">Sign In</button></p>
      </div>
    </section>

    <section id="notify-settings-panel" class="card hidden" data-tab="alerts">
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
            <input id="prof_email" type="email" maxlength="120" placeholder="you@example.com" data-i18n-placeholder="acc2_ph_email2" />
          </div>
          <div class="form-field">
            <label for="prof_phone" data-i18n="lbl_mobile_num">WhatsApp / SMS Mobile Number</label>
            <input id="prof_phone" type="tel" maxlength="20" placeholder="9876543210 or +919876543210" data-i18n-placeholder="acc2_ph_phone2" />
          </div>
          <div class="form-field">
            <label for="prof_notify_channel" data-i18n="lbl_pref_chan">Preferred Delivery Channel</label>
            <select id="prof_notify_channel">
              <option value="IN_APP" data-i18n="acc2_ch_app">In-App Alerts Only</option>
              <option value="EMAIL" data-i18n="acc2_ch_email">Email Only</option>
              <option value="WHATSAPP" data-i18n="acc2_ch_wa">WhatsApp Only</option>
              <option value="SMS" data-i18n="acc2_ch_sms">SMS Text Only</option>
              <option value="ALL" data-i18n="acc2_ch_all">All Configured Channels (Email + WhatsApp + SMS)</option>
            </select>
          </div>
        </div>
        <div id="notify-save-status" class="info-box hidden" aria-live="polite"></div>
        <button type="submit" class="btn btn-secondary btn-sm" data-i18n="btn_save_notify">Save Notification Settings</button>
      </form>
      <div id="email-verify-box" class="info-box hidden">
        <strong data-i18n="acc3_ev_h">Verify your email</strong>
        <span id="ev-state" class="pill"></span>
        <p id="ev-need" class="muted hidden" data-i18n="acc3_ev_need">Enter your email address above, then press Send code. We save it first.</p>
        <div id="ev-controls" class="ev-row">
          <button id="ev-send" type="button" class="btn btn-secondary btn-sm" data-i18n="acc3_ev_send">Send code</button>
          <input id="ev-code" type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="6-digit code" data-i18n-placeholder="acc3_ev_code_ph" aria-label="6-digit code" />
          <button id="ev-check" type="button" class="btn btn-primary btn-sm" data-i18n="acc3_ev_check">Verify</button>
        </div>
        <div id="ev-msg" class="muted" aria-live="polite"></div>
      </div>
      <div id="invite-redeem-box" class="info-box hidden">
        <strong data-i18n="acc3_inv_h">Have an admin invite?</strong>
        <p class="muted" data-i18n="acc3_inv_sub">Verify your email first. An invite works only for the email address it was sent to.</p>
        <div class="ev-row">
          <input id="inv-token" type="text" autocomplete="off" maxlength="80" placeholder="Paste invite code" data-i18n-placeholder="acc3_inv_ph" aria-label="Invite code" />
          <button id="inv-redeem" type="button" class="btn btn-secondary btn-sm" data-i18n="acc3_inv_btn">Use invite</button>
        </div>
        <div id="inv-msg" class="muted" aria-live="polite"></div>
      </div>
      <h3 class="superadmin-sub-heading" data-i18n="outbox_h">Dispatched Notification Outbox</h3>
      <div class="table-wrap">
        <table class="data-table" id="notify-outbox-table">
          <thead>
            <tr>
              <th data-i18n="acc2_th_channel">Channel</th>
              <th data-i18n="acc2_th_recipient">Recipient</th>
              <th data-i18n="acc2_th_trigger">Trigger</th>
              <th data-i18n="acc2_th_message">Message</th>
              <th data-i18n="acc2_th_status">Status</th>
              <th data-i18n="acc2_th_sent">Sent At (UTC)</th>
            </tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
      <div id="notify-outbox-pager" class="pager-bar hidden"></div>

    </section>

    <section id="mfa-settings-panel" class="card hidden" data-tab="security">
      <div class="card-header">
        <div>
          <h2 data-i18n="acc2_mfa_h">Two-Factor Authentication (Authenticator App / TOTP)</h2>
          <p id="mfa-status-text" class="muted" aria-live="polite" data-i18n="acc2_mfa_sub">Protect your VaultStep account with a 6-digit TOTP authenticator app (Google Authenticator / Authy).</p>
        </div>
        <button id="btn-mfa-setup" type="button" class="btn btn-primary btn-sm" data-i18n="acc2_mfa_setup">Setup Authenticator MFA</button>
        <button id="btn-mfa-disable" type="button" class="btn btn-secondary btn-sm hidden" data-i18n="acc2_mfa_off">Disable MFA</button>
      </div>
      <div id="mfa-setup-box" class="info-box hidden">
        <p>
          <strong data-i18n="acc2_step1">Step 1:</strong> Add this secret key to your Authenticator app:
          <code id="mfa-secret-code"></code>
          <button id="btn-mfa-copy" type="button" class="btn btn-secondary btn-sm" data-i18n="acc2_copy_key">Copy Key</button>
        </p>
        <div class="input-row">
          <input id="mfa-verify-code" type="text" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" placeholder="Enter 6-digit code to verify" data-i18n-placeholder="acc2_ph_code_verify" />
          <button id="btn-mfa-verify" type="button" class="btn btn-primary btn-sm" data-i18n="acc2_verify_on">Verify &amp; Enable</button>
        </div>
        <div id="mfa-setup-error" class="field-error" role="alert"></div>
      </div>
      <div id="mfa-disable-box" class="info-box hidden">
        <p><strong data-i18n="acc2_confirm_off">Confirm Disable MFA:</strong> Enter your current 6-digit authenticator code to disable two-factor authentication.</p>
        <div class="input-row">
          <input id="mfa-disable-code" type="text" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" placeholder="Current 6-digit code" data-i18n-placeholder="acc2_ph_code_now" />
          <button id="btn-mfa-disable-confirm" type="button" class="btn btn-primary btn-sm" data-i18n="acc2_confirm">Confirm Disable</button>
        </div>
        <div id="mfa-disable-error" class="field-error" role="alert"></div>
      </div>
    </section>

    <section id="privacy-panel" class="card hidden" data-tab="privacy">
      <div class="card-header"><div>
        <h2 data-i18n="acc2_privacy_h">Your data and privacy</h2>
        <p class="muted" data-i18n="acc2_privacy_sub">You control what VaultStep keeps. Erasing is permanent.</p>
      </div></div>
      <div class="dpdp-erasure-box">
        <h3 data-i18n="dpdp_erase_h">Right to Erasure (India DPDP Act, 2023)</h3>
        <p class="muted" data-i18n="dpdp_erase_sub">Permanently erase your account, saved FD/RD portfolio, notification history, and planner preferences.</p>
        <form id="self-delete-form" class="nl-row" novalidate>
          <input id="self-delete-password" type="password" maxlength="128" required placeholder="Confirm current password" data-i18n-placeholder="acc2_ph_pw_confirm" />
          <button type="submit" class="btn btn-secondary btn-sm" data-i18n="dpdp_erase_btn">Erase My Account</button>
        </form>
        <div id="self-delete-status" class="form-alert hidden" role="alert"></div>
      </div>
    </section>
    <section id="superadmin-dashboard-panel" class="card hidden" data-tab="admin">
      <div class="card-header">
        <div>
          <h2 data-i18n="super_dash_h">SuperAdmin Platform &amp; User Activity Dashboard</h2>
          <p id="superadmin-dash-sub" class="muted" data-i18n="acc2_loading_sa">Loading platform summary &amp; per-user activity...</p>
        </div>
        <button id="btn-refresh-superadmin" type="button" class="btn btn-secondary btn-sm" data-i18n="btn_refresh_act">Refresh Activity</button>
      </div>
      <h3 class="superadmin-sub-heading" data-i18n="acc4_ap_h">Sign-up approvals</h3>
      <label class="senior-toggle"><input id="approval-switch" type="checkbox" /> <span data-i18n="acc4_ap_switch">Require my approval for every new sign-up</span></label>
      <div id="approval-msg" class="muted" aria-live="polite"></div>
      <div class="table-wrap">
        <table class="data-table" id="pending-users-table">
          <thead><tr><th data-i18n="acc4_ap_th_name">Name</th><th data-i18n="acc3_si_th_email">Email</th><th data-i18n="acc4_ap_th_when">Signed up (UTC)</th><th></th></tr></thead>
          <tbody></tbody>
        </table>
      </div>
      <div id="superadmin-mfa-policy-bar" class="info-box">
        <strong data-i18n="acc2_pol_lbl">Platform MFA Policy:</strong>
        <select id="superadmin-mfa-policy" aria-label="Platform MFA Policy">
          <option value="off" data-i18n="acc2_pol_off">Off (Disabled globally)</option>
          <option value="optional" data-i18n="acc2_pol_opt">Optional (Users can enable TOTP)</option>
          <option value="required" data-i18n="acc2_pol_req">Required (Enforce TOTP for all users)</option>
        </select>
        <button id="btn-save-mfa-policy" type="button" class="btn btn-secondary btn-sm" data-i18n="acc2_pol_save">Save MFA Policy</button>
        <span id="superadmin-mfa-status" class="muted" aria-live="polite"></span>
      </div>
      <div id="superadmin-kpi-grid" class="kpi-grid"></div>
      <h3 class="superadmin-sub-heading" data-i18n="super_user_h">User-Specific Activity Summary</h3>
      <div class="table-wrap">
        <table class="data-table" id="superadmin-activity-table">
          <thead>
            <tr>
              <th data-i18n="acc2_th_user">User</th>
              <th data-i18n="acc2_th_role">Role</th>
              <th data-i18n="acc2_th_status">Status</th>
              <th data-i18n="acc2_th_deposits">Deposits (₹ Total)</th>
              <th data-i18n="acc2_th_plans">Plans Run</th>
              <th data-i18n="acc2_th_alerts">Alerts</th>
              <th data-i18n="acc2_th_feedback">Feedback</th>
              <th data-i18n="acc2_th_last">Last Activity</th>
              <th data-i18n="acc4_ap_th_access">Access</th>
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
              <th data-i18n="acc2_th_time">Timestamp (UTC)</th>
              <th data-i18n="acc2_th_who">User / Actor</th>
              <th data-i18n="acc2_th_action">Action</th>
              <th data-i18n="acc2_th_summary">Summary</th>
            </tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
      <div id="superadmin-recent-pager" class="pager-bar hidden"></div>

      <h3 class="superadmin-sub-heading" data-i18n="acc3_si_h">Invite an admin</h3>
      <p class="muted" data-i18n="acc3_si_sub">Enter the person's email. They get a one-time code that works only for that address, for 48 hours.</p>
      <div class="ev-row">
        <input id="si-email" type="email" maxlength="120" placeholder="name@example.com" data-i18n-placeholder="acc3_si_ph" aria-label="Email" />
        <button id="si-send" type="button" class="btn btn-secondary btn-sm" data-i18n="acc3_si_btn">Send invite</button>
      </div>
      <div id="si-msg" class="muted" aria-live="polite"></div>
      <div class="table-wrap">
        <table class="data-table" id="si-pending-table">
          <thead><tr><th data-i18n="acc3_si_th_email">Email</th><th data-i18n="acc3_si_th_exp">Expires (UTC)</th><th></th></tr></thead>
          <tbody></tbody>
        </table>
      </div>

      <h3 class="superadmin-sub-heading" data-i18n="acc2_audit_h">Admin action log</h3>
      <div class="table-wrap">
        <table class="data-table" id="superadmin-audit-table">
          <thead>
            <tr>
              <th data-i18n="acc2_th_time">Timestamp (UTC)</th>
              <th data-i18n="acc2_th_who">User / Actor</th>
              <th data-i18n="acc2_th_action">Action</th>
              <th data-i18n="acc2_th_summary">Summary</th>
            </tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
    </section>

    <section id="admin-users-panel" class="card hidden" data-tab="admin">
      <div class="card-header">
        <div>
          <h2 data-i18n="admin_users_h">Admin User &amp; Role Management</h2>
          <p id="admin-guest-summary" class="muted" data-i18n="acc2_loading_users">Loading user directory...</p>
          <p id="admin-invite-hint" class="muted hidden"></p>
        </div>
        <button id="btn-purge-dormant" type="button" class="btn btn-secondary btn-sm" data-i18n="btn_purge_dormant">Purge Dormant Guest Sessions</button>
      </div>
      <div id="admin-action-status" class="info-box hidden" aria-live="polite"></div>
      <div class="table-wrap">
        <table class="data-table" id="admin-users-table">
          <thead>
            <tr>
              <th data-i18n="acc2_th_username">Username</th>
              <th data-i18n="acc2_th_display">Display Name</th>
              <th data-i18n="acc2_th_role">Role</th>
              <th data-i18n="acc2_th_deposits">Deposits</th>
              <th data-i18n="acc2_th_status">Status</th>
              <th data-i18n="acc2_th_action">Action</th>
            </tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
      <div id="admin-users-pager" class="pager-bar hidden"></div>
    </section>
    </div>
    """
    return _layout("/account", csrf_token, body)


def render_privacy_page(csrf_token: str) -> str:
    body = f"""
    <article class="card prose">
      <h1 data-i18n="priv_title">Privacy Policy (Aligned with India DPDP Act, 2023)</h1>
      <p class="muted">Effective Date: December 2026 • Data Fiduciary: {APP_NAME}</p>
      <nav class="input-row" aria-label="Privacy policy sections">
        <a href="#priv-1" class="chip">1. Data Minimization</a>
        <a href="#priv-2" class="chip">2. Cookies</a>
        <a href="#priv-3" class="chip">3. DPDP Rights</a>
        <a href="#priv-4" class="chip">4. Grievance</a>
      </nav>
      <details id="priv-1" class="guide-toggle" open>
        <summary data-i18n="priv_h1">1. Data Minimization &amp; Optional Alert Contacts</summary>
        <p data-i18n="priv_p1">
          {APP_NAME} is designed as a privacy-first financial planning simulator. We do not collect
          Aadhaar numbers, PAN, or bank account credentials. During optional registration, you may optionally provide an
          email address and/or mobile number (WhatsApp / SMS) strictly for receiving
          FD/RD maturity reminders and triggered bank rate alerts.
        </p>
      </details>
      <details id="priv-2" class="guide-toggle">
        <summary data-i18n="priv_h2">2. Cookies &amp; Session Storage</summary>
        <ul>
          <li><strong>Essential Session Cookie ({APP_NAME}):</strong> A single HMAC-signed, <code>HttpOnly</code>, <code>SameSite=Lax</code> cookie keeps your planning requests, rate alerts, and learned preferences isolated to your browser.</li>
          <li><strong>Optional Usage Analytics:</strong> Recorded only when you click <em>Allow Analytics</em> in the consent banner.</li>
        </ul>
      </details>
      <details id="priv-3" class="guide-toggle">
        <summary data-i18n="priv_h3">3. Your Rights Under DPDP Act, 2023</summary>
        <p data-i18n="priv_p3">
          You may erase all planning history, alerts, and feedback stored for your session at any time using the
          Reset Session Data action on the planner or by contacting our Grievance Desk.
        </p>
      </details>
      <details id="priv-4" class="guide-toggle">
        <summary data-i18n="priv_h4">4. Grievance &amp; Contact</summary>
        <p>{escape_html(GRIEVANCE_OFFICER)}<br/>{escape_html(CONTACT_ADDRESS)}<br/>Email: <a href="mailto:{escape_html(CONTACT_EMAIL)}">{escape_html(CONTACT_EMAIL)}</a></p>
      </details>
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
