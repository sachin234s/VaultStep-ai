"""Server-rendered HTML page shells with full SEO, Open Graph, DPDP cookie banner, and 404 support."""

from __future__ import annotations

from app.config import APP_NAME, CONTACT_ADDRESS, CONTACT_EMAIL, GRIEVANCE_OFFICER
from app.security import escape_html

PAGE_META: dict[str, dict[str, str]] = {
    "/": {
        "title": f"{APP_NAME} — Indian Bank FD & RD AI Strategy Planner",
        "description": "Plan Indian Fixed Deposits & Recurring Deposits in real time. Optimize monthly income, multi-year jewellery & travel step-up goals, RBI policy timing, TDS, and DICGC safety.",
    },
    "/rates": {
        "title": f"Indian Bank FD & RD Interest Rates & Alerts | {APP_NAME}",
        "description": "Compare PSU, Private, and Small Finance Bank FD/RD interest rates across India, simulate RBI rate shifts, and set instant rate-change alerts.",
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
  <link rel="stylesheet" href="/static/styles.css" />
</head>
<body data-page="{escape_html(path)}">
  <a class="skip-link" href="#main-content">Skip to main content</a>
  <header class="site-header">
    <div class="container header-inner">
      <a class="brand" href="/">
        <img src="/favicon-32x32.png" alt="VaultStep emblem showing ascending deposit steps" width="32" height="32" />
        <div>
          <span class="brand-name">{APP_NAME}</span>
          <span class="brand-sub">India FD &amp; RD AI Planner</span>
        </div>
      </a>
      <nav class="main-nav" aria-label="Primary navigation">
        <a href="/" class="{'active' if path == '/' else ''}">Strategy Planner</a>
        <a href="/rates" class="{'active' if path == '/rates' else ''}">Bank Rates &amp; Alerts</a>
        <a href="/privacy" class="{'active' if path == '/privacy' else ''}">Privacy</a>
        <a href="/terms" class="{'active' if path == '/terms' else ''}">Terms</a>
      </nav>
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
        <p class="muted">
          Deterministic Indian bank FD/RD math paired with RBI policy timing, Section 194A TDS awareness,
          and ₹5,00,000 DICGC per-bank safety checks.
        </p>
      </div>
      <div>
        <h3>Platform &amp; Compliance</h3>
        <ul class="footer-links">
          <li><a href="/">Dual-Mode Strategy Planner</a></li>
          <li><a href="/rates">Live Bank Rate Matrix &amp; Alerts</a></li>
          <li><a href="/privacy">Privacy Policy (DPDP Act 2023)</a></li>
          <li><a href="/terms">Terms &amp; Educational Disclaimer</a></li>
        </ul>
      </div>
      <div>
        <h3>Contact &amp; Grievance</h3>
        <p class="muted">{escape_html(CONTACT_ADDRESS)}</p>
        <p class="muted">Email: <a href="mailto:{escape_html(CONTACT_EMAIL)}">{escape_html(CONTACT_EMAIL)}</a></p>
        <p class="muted">{escape_html(GRIEVANCE_OFFICER)}</p>
      </div>
    </div>
    <div class="container footer-bottom">
      <span>Educational &amp; Simulation Tool Only — Not a SEBI-registered Investment Adviser or Deposit-Taking Bank.</span>
    </div>
  </footer>

  <!-- Sticky Mobile CTA -->
  <div class="sticky-mobile-cta" role="region" aria-label="Quick mobile planner action">
    <a href="/#planner-workspace" class="btn btn-primary btn-block">Plan My FD / RD Strategy</a>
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

  <script src="/static/app.js" defer></script>
</body>
</html>"""


def render_home_page(csrf_token: str) -> str:
    body = """
    <section class="hero">
      <div class="hero-copy">
        <span class="pill">India-First • ₹5L DICGC Guardrails • Section 194A TDS Aware</span>
        <h1>Turn Your Savings Into an Intelligent FD &amp; RD Strategy</h1>
        <p class="lead">
          Compare PSU, Private &amp; Small Finance Bank rates, optimize lump sums for constant monthly income,
          or plan annual salary increments across recurring <strong>Travel</strong> &amp; <strong>Jewellery</strong> goals.
        </p>
        <div class="hero-cta-row">
          <a href="#planner-workspace" class="btn btn-primary btn-lg">Build My FD / RD Strategy</a>
          <a href="/rates" class="btn btn-secondary btn-lg">Check Bank Rates &amp; Alerts</a>
        </div>
        <div class="hero-metrics">
          <div class="metric-chip"><strong>Quarterly Compounding</strong><span>Indian Bank Standard</span></div>
          <div class="metric-chip"><strong>₹50k / ₹1L TDS</strong><span>Sec 194A Thresholds</span></div>
          <div class="metric-chip"><strong>Adaptive AI</strong><span>Learns From Feedback</span></div>
        </div>
      </div>
      <div class="hero-visual">
        <img src="/og-image.png" alt="VaultStep visual preview showing ascending FD and RD step-up returns" class="hero-card-img" width="600" height="315" />
      </div>
    </section>

    <section id="alert-banner-area" class="alert-strip hidden" aria-live="polite"></section>

    <section id="planner-workspace" class="planner-grid">
      <div class="card">
        <div class="card-header">
          <h2>1. Describe Your Goal or Configure Inputs</h2>
          <button id="btn-reset-session" type="button" class="btn-link" title="Clear session history and learned preferences">Reset Session Data</button>
        </div>

        <!-- Natural Language AI Prompt -->
        <form id="nl-form" class="nl-box" novalidate>
          <label for="nl-prompt">Ask in plain English (AI parses amounts, goals &amp; cadence):</label>
          <div class="nl-row">
            <input id="nl-prompt" name="prompt" type="text" maxlength="350"
              placeholder="e.g. I have 10 lakh and need constant monthly income" />
            <button id="btn-nl-submit" type="submit" class="btn btn-primary">Auto-Plan</button>
          </div>
          <div id="nl-error" class="field-error" role="alert"></div>
          <div class="preset-chips">
            <span class="muted">Try scenarios:</span>
            <button type="button" class="chip" data-preset="lump">₹10L Lump Sum + Monthly Income</button>
            <button type="button" class="chip" data-preset="goals">₹35k/mo + 10% Increment (Travel 1Y + Jewellery 3Y)</button>
            <button type="button" class="chip" data-preset="senior">Senior Citizen ₹15L Safe PSU Income</button>
          </div>
        </form>

        <!-- Mode Switcher Tabs -->
        <div class="tabs" role="tablist" aria-label="Planning mode">
          <button id="tab-lump" type="button" role="tab" aria-selected="true" class="tab active" data-mode="lump_sum">
            Mode A: Lump-Sum Income &amp; Ladder
          </button>
          <button id="tab-goals" type="button" role="tab" aria-selected="false" class="tab" data-mode="monthly_goals">
            Mode B: Monthly Increment &amp; Goals
          </button>
        </div>

        <!-- Mode A Form -->
        <form id="lump-form" class="mode-form" novalidate>
          <div class="form-grid">
            <div class="form-field">
              <label for="corpus_inr">Investment Corpus (₹)</label>
              <input id="corpus_inr" name="corpus_inr" type="number" min="5000" max="100000000" step="1000" value="1000000" required />
              <small class="hint" id="corpus_hint">₹10,00,000</small>
              <span class="field-error" data-err="corpus_inr"></span>
            </div>
            <div class="form-field">
              <label for="expected_monthly_income_inr">Expected Monthly Income (₹, 0 = Growth)</label>
              <input id="expected_monthly_income_inr" name="expected_monthly_income_inr" type="number" min="0" max="10000000" step="500" value="5500" />
              <span class="field-error" data-err="expected_monthly_income_inr"></span>
            </div>
            <div class="form-field">
              <label for="horizon_months">Horizon (Months)</label>
              <input id="horizon_months" name="horizon_months" type="number" min="6" max="120" value="36" required />
              <span class="field-error" data-err="horizon_months"></span>
            </div>
            <div class="form-field">
              <label for="lump_tax_slab">Income Tax Slab</label>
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
              <label for="lump_policy">RBI Monetary Policy Outlook</label>
              <select id="lump_policy" name="policy_stance">
                <option value="RATE_CUT_EXPECTED" selected>Rate-Cut Expected (Lock Longer Tenures)</option>
                <option value="HOLD_NEUTRAL">Neutral / Hold (Capture 400D–444D Specials)</option>
                <option value="RATE_HIKE_EXPECTED">Rate-Hike Expected (Stay Short &amp; Liquid)</option>
              </select>
            </div>
            <div class="form-field checkboxes">
              <label><input type="checkbox" name="senior_citizen" id="lump_senior" /> Senior Citizen (60+ yrs: +0.50% &amp; ₹1L TDS limit)</label>
              <label><input type="checkbox" name="reinvest_interest" id="lump_reinvest" checked /> Sweep spare monthly interest into an RD</label>
            </div>
          </div>
          <div class="tier-group">
            <span class="tier-label">Allowed Bank Tiers:</span>
            <label><input type="checkbox" name="lump_tiers" value="PSU" checked /> PSU (SBI, BoB)</label>
            <label><input type="checkbox" name="lump_tiers" value="PRIVATE" checked /> Private (HDFC, ICICI)</label>
            <label><input type="checkbox" name="lump_tiers" value="SFB" checked /> Small Finance Banks (≤₹5L DICGC)</label>
          </div>
          <span class="field-error" data-err="allowed_bank_tiers"></span>
          <div id="lump-form-error" class="form-alert hidden" role="alert"></div>
          <button id="btn-lump-submit" type="submit" class="btn btn-primary btn-block">Calculate Lump-Sum Strategy</button>
        </form>

        <!-- Mode B Form -->
        <form id="goals-form" class="mode-form hidden" novalidate>
          <div class="form-grid">
            <div class="form-field">
              <label for="monthly_savings_inr">Monthly Savings Capacity (₹)</label>
              <input id="monthly_savings_inr" name="monthly_savings_inr" type="number" min="500" max="10000000" step="500" value="35000" required />
              <span class="field-error" data-err="monthly_savings_inr"></span>
            </div>
            <div class="form-field">
              <label for="annual_step_up_pct">Annual Increment / Step-Up (%)</label>
              <input id="annual_step_up_pct" name="annual_step_up_pct" type="number" min="0" max="50" step="1" value="10" required />
              <span class="field-error" data-err="annual_step_up_pct"></span>
            </div>
            <div class="form-field">
              <label for="goals_tax_slab">Income Tax Slab</label>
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
              <label for="goals_policy">RBI Monetary Policy Outlook</label>
              <select id="goals_policy" name="policy_stance">
                <option value="RATE_CUT_EXPECTED" selected>Rate-Cut Expected</option>
                <option value="HOLD_NEUTRAL">Neutral / Hold</option>
                <option value="RATE_HIKE_EXPECTED">Rate-Hike Expected</option>
              </select>
            </div>
          </div>

          <div class="goals-list-header">
            <h3>Recurring Goals (Travel, Jewellery, Gadgets, Education)</h3>
            <button id="btn-add-goal" type="button" class="btn btn-secondary btn-sm">+ Add Goal</button>
          </div>
          <div id="goals-rows"></div>
          <span class="field-error" data-err="goals"></span>

          <div class="form-field checkboxes">
            <label><input type="checkbox" id="goals_inflation" checked /> Adjust future goal targets for inflation (Travel/Gold)</label>
            <label><input type="checkbox" id="goals_senior" /> Senior Citizen (60+)</label>
          </div>
          <div class="tier-group">
            <span class="tier-label">Allowed Bank Tiers:</span>
            <label><input type="checkbox" name="goals_tiers" value="PSU" checked /> PSU</label>
            <label><input type="checkbox" name="goals_tiers" value="PRIVATE" checked /> Private</label>
            <label><input type="checkbox" name="goals_tiers" value="SFB" checked /> SFB</label>
          </div>
          <div id="goals-form-error" class="form-alert hidden" role="alert"></div>
          <button id="btn-goals-submit" type="submit" class="btn btn-primary btn-block">Calculate Increment &amp; Goal Plan</button>
        </form>
      </div>

      <!-- Results & Intelligence Column -->
      <div class="card results-card">
        <div class="card-header">
          <h2>2. Strategy Output &amp; Adaptive Intelligence</h2>
          <span id="loading-pill" class="loading-pill hidden">Computing exact ₹ math...</span>
        </div>

        <div id="results-empty" class="empty-state">
          <p>Submit a scenario or click a preset chip on the left to generate your personalized FD/RD ladder, post-tax projections, DICGC safety check, and policy guidance.</p>
        </div>

        <div id="results-content" class="hidden" aria-live="polite"></div>
      </div>
    </section>

    <!-- Learned Preferences, Rate Alert Quick Form & Session History -->
    <section class="lower-grid">
      <div class="card">
        <h2>Your Adaptive Profile &amp; Session History</h2>
        <div id="learned-profile-box" class="info-box">Loading session preferences...</div>
        <h3>Recent Searches &amp; Strategies in This Session</h3>
        <ul id="session-history-list" class="history-list">
          <li class="muted">No saved requests yet in this session.</li>
        </ul>
      </div>

      <div class="card">
        <h2>Set Interest Rate Change Alert</h2>
        <p class="muted">Get notified in-app whenever your chosen bank revises FD rates above or below your target.</p>
        <form id="quick-alert-form" class="alert-form" novalidate>
          <div class="form-field">
            <label for="alert_bank_id">Bank</label>
            <select id="alert_bank_id" name="bank_id">
              <option value="sbi">State Bank of India (SBI)</option>
              <option value="bob">Bank of Baroda</option>
              <option value="hdfc">HDFC Bank</option>
              <option value="icici">ICICI Bank</option>
              <option value="ujjivan">Ujjivan Small Finance Bank</option>
              <option value="equitas">Equitas Small Finance Bank</option>
            </select>
          </div>
          <div class="form-grid-2">
            <div class="form-field">
              <label for="alert_direction">Trigger Condition</label>
              <select id="alert_direction" name="direction">
                <option value="ABOVE_OR_EQUAL">Rate rises ≥ target</option>
                <option value="BELOW_OR_EQUAL">Rate drops ≤ target</option>
              </select>
            </div>
            <div class="form-field">
              <label for="alert_target_rate">Target FD Rate (% p.a.)</label>
              <input id="alert_target_rate" name="target_rate" type="number" step="0.05" min="3" max="12" value="7.50" required />
            </div>
          </div>
          <div id="alert-form-error" class="field-error" role="alert"></div>
          <button id="btn-alert-submit" type="submit" class="btn btn-secondary btn-block">Create Rate Alert</button>
        </form>
        <div id="active-alerts-box" class="alerts-list"></div>
      </div>
    </section>
    """
    return _layout("/", csrf_token, body)


def render_rates_page(csrf_token: str) -> str:
    body = """
    <section class="page-header">
      <h1>Indian Bank FD &amp; RD Rate Matrix &amp; Alert Simulator</h1>
      <p class="muted">Track PSU, Private, and Small Finance Bank slabs. Test RBI-driven rate changes below to watch your active alerts trigger immediately.</p>
    </section>

    <section class="card">
      <div class="toolbar">
        <div class="filter-group">
          <label for="tier-filter">Filter Bank Tier:</label>
          <select id="tier-filter">
            <option value="">All Tiers</option>
            <option value="PSU">PSU Banks</option>
            <option value="PRIVATE">Private Banks</option>
            <option value="SFB">Small Finance Banks</option>
          </select>
        </div>
        <form id="simulate-rate-form" class="sim-form">
          <label for="sim-bank">Simulate Rate Move:</label>
          <select id="sim-bank" name="bank_id">
            <option value="sbi">SBI</option>
            <option value="bob">Bank of Baroda</option>
            <option value="hdfc">HDFC Bank</option>
            <option value="icici">ICICI Bank</option>
            <option value="ujjivan">Ujjivan SFB</option>
            <option value="equitas">Equitas SFB</option>
          </select>
          <select id="sim-delta" name="delta_bps">
            <option value="25">+25 bps (+0.25%)</option>
            <option value="50">+50 bps (+0.50%)</option>
            <option value="-25">-25 bps (-0.25%)</option>
            <option value="-50">-50 bps (-0.50%)</option>
          </select>
          <button type="submit" class="btn btn-primary btn-sm">Apply Market Shift</button>
        </form>
      </div>
      <div id="sim-status" class="info-box hidden" aria-live="polite"></div>
      <div class="table-wrap">
        <table class="data-table" id="rates-table">
          <thead>
            <tr>
              <th>Bank</th>
              <th>Tier</th>
              <th>Tenure</th>
              <th>Regular FD</th>
              <th>Senior FD</th>
              <th>Regular RD</th>
              <th>Senior RD</th>
            </tr>
          </thead>
          <tbody>
            <tr><td colspan="7" class="muted">Loading bank rate snapshots...</td></tr>
          </tbody>
        </table>
      </div>
    </section>
    """
    return _layout("/rates", csrf_token, body)


def render_privacy_page(csrf_token: str) -> str:
    body = f"""
    <article class="card prose">
      <h1>Privacy Policy (Aligned with India DPDP Act, 2023)</h1>
      <p class="muted">Effective Date: December 2026 • Data Fiduciary: {APP_NAME}</p>
      <h2>1. Data Minimization &amp; Zero-PII Principle</h2>
      <p>
        {APP_NAME} is designed as a privacy-first financial planning simulator. We do <strong>not</strong> collect
        Aadhaar numbers, PAN, bank account numbers, phone numbers, or passwords.
      </p>
      <h2>2. Cookies &amp; Session Storage</h2>
      <ul>
        <li><strong>Essential Session Cookie ({APP_NAME}):</strong> A single HMAC-signed, <code>HttpOnly</code>, <code>SameSite=Lax</code> cookie keeps your planning requests, rate alerts, and learned preferences isolated to your browser.</li>
        <li><strong>Optional Usage Analytics:</strong> Recorded only when you click <em>Allow Analytics</em> in the consent banner.</li>
      </ul>
      <h2>3. Your Rights Under DPDP Act, 2023</h2>
      <p>
        You may erase all planning history, alerts, and feedback stored for your session at any time using the
        <em>Reset Session Data</em> action on the planner or by contacting our Grievance Desk.
      </p>
      <h2>4. Grievance &amp; Contact</h2>
      <p>{escape_html(GRIEVANCE_OFFICER)}<br/>{escape_html(CONTACT_ADDRESS)}<br/>Email: <a href="mailto:{escape_html(CONTACT_EMAIL)}">{escape_html(CONTACT_EMAIL)}</a></p>
    </article>
    """
    return _layout("/privacy", csrf_token, body)


def render_terms_page(csrf_token: str) -> str:
    body = f"""
    <article class="card prose">
      <h1>Terms, Conditions &amp; Regulatory Disclosures</h1>
      <p class="muted">Last Updated: December 2026</p>
      <h2>1. Educational &amp; Simulation Tool Only</h2>
      <p>
        {APP_NAME} provides deterministic mathematical projections and macro-policy educational guidance. It is
        <strong>not</strong> a SEBI-registered Investment Adviser, RBI-licensed bank, or deposit broker. Always verify
        live slab rates, premature withdrawal penalties, and special tenure rules on official bank websites before booking.
      </p>
      <h2>2. Deposit Insurance (DICGC) &amp; Bank Selection</h2>
      <p>
        Scheduled commercial bank and Small Finance Bank deposits in India are insured by the Deposit Insurance and
        Credit Guarantee Corporation (DICGC) up to <strong>₹5,00,000 per depositor per bank</strong> (principal + interest combined).
      </p>
      <h2>3. Tax &amp; Section 194A TDS Assumptions</h2>
      <p>
        Projections use user-selected income tax slabs and statutory Section 194A bank TDS thresholds
        (₹50,000/year for regular citizens; ₹1,00,000/year for senior citizens aged 60+). Consult a Chartered Accountant
        for personalized tax filing, Form 15G/15H eligibility, and cess/surcharge applicability.
      </p>
      <h2>4. Contact Information</h2>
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
      <h1>Thank You!</h1>
      <p class="lead">{escape_html(msg)}</p>
      <div class="hero-cta-row center-row">
        <a href="/" class="btn btn-primary">Return to Strategy Planner</a>
        <a href="/rates" class="btn btn-secondary">Simulate Rate Shifts &amp; Alerts</a>
      </div>
    </section>
    """
    return _layout("/thank-you", csrf_token, body)


def render_404_page(csrf_token: str, missing_path: str) -> str:
    body = f"""
    <section class="card prose center-card">
      <span class="pill">HTTP 404</span>
      <h1>Page Not Found</h1>
      <p class="lead">We could not find <code>{escape_html(missing_path)}</code> on {APP_NAME}.</p>
      <div class="hero-cta-row center-row">
        <a href="/" class="btn btn-primary">Go to FD/RD Planner</a>
        <a href="/rates" class="btn btn-secondary">View Bank Rate Matrix</a>
      </div>
    </section>
    """
    return _layout("/404", csrf_token, body)
