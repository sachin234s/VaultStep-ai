# VaultStep — Indian Bank FD & RD AI Investment Planner
## Product, Security & Technical Architecture Specification (POC v1.0)

---

## 1. Executive Summary & Value Proposition

**VaultStep** is a real-time, India-first **Fixed Deposit (FD) and Recurring Deposit (RD) Strategy Planner**. Unlike conventional rate-comparison tables or single-deposit calculators, it translates a user's **cashflow reality**—either a lump-sum corpus or monthly savings with annual salary step-ups—into a concrete, multi-bank, tax-aware, and DICGC-insured deposit strategy.

### Why It Differentiates from Existing Indian Platforms
| Capability | Typical Calculators / Aggregators | **VaultStep** |
| :--- | :--- | :--- |
| Rate Comparison | Static bank tables | Tracked PSU / Private / SFB slabs with **rate-change alerts** |
| Strategy Synthesis | Single FD or single RD calculation | **Hybrid FD + RD + Monthly Payout Ladder** solved deterministically |
| Multi-Goal Sinking Funds | Not supported | Allocates monthly savings + **annual increment %** across recurring goals (e.g., annual Travel + 3-year Jewellery) |
| Indian Policy & Tax | Pre-tax headline yield only | Models **RBI Repo Rate cycle**, **Income Tax slab**, **Section 194A TDS** (`₹50k` regular / `₹1L` senior citizen), and **DICGC ₹5L per-bank cap** |
| Session & Feedback Learning | Stateless | Persists user session history, captures per-widget feedback, and adapts future strategy rankings & explanations |

---

## 2. Indian User Perspective & Domain Rules

1. **Indian Numbering System (`en-IN`):** All monetary inputs and outputs render in `₹` using Lakhs and Crores formatting (`₹10,00,000`), alongside human-readable labels (`₹10.00 L`).
2. **Bank Tier Risk Preference:** Users can filter or weight across:
   - **PSU Banks** (SBI, Bank of Baroda, PNB, Canara Bank)
   - **Large Private Banks** (HDFC, ICICI, Axis, Kotak Mahindra)
   - **Small Finance Banks (SFBs)** (Ujjivan, Equitas, Suryoday, Jana) — higher yield, strictly capped at `<= ₹5,00,000` total principal + accrued interest per bank for **DICGC** deposit insurance safety.
3. **Senior Citizen Advantage (Age 60+):** Automatically applies senior citizen `+0.50%` (or bank-specific) rate uplift and the `₹1,00,000` Section 194A TDS threshold (vs. `₹50,000` for non-senior bank depositors; `₹10,000` for NBFCs).
4. **RBI Monetary Policy & Macro Stance:**
   - **Dovish / Rate-Cut Expected:** Recommends locking longer-tenure FDs/RDs (2–5 years) immediately before banks cut slab rates.
   - **Neutral / Hold:** Balances liquidity ladders (1Y / 2Y / 3Y) with special high-yield tenures (e.g., 400-day / 444-day).
   - **Hawkish / Rate-Hike Expected:** Recommends shorter tenures (6M–1Y) to re-price upward at renewal.
5. **Goal Inflation Guardrail:** Allows users to apply goal-specific inflation (default e.g. `6.5%` for Travel, `8.5%` for Jewellery/Gold) so future targets are not underfunded.

---

## 3. Deterministic Financial Math Engine (Zero LLM Hallucination)

> **Architectural Rule:** The AI/NLP layer **never** calculates interest, payouts, taxes, or maturity values. It parses intent and explains results; all `₹` numbers come strictly from `engine/math_engine.py`.

### 3.1 Fixed Deposit (Cumulative — Quarterly Compounding)
Standard Indian scheduled banks compound FD interest quarterly:
$$A = P \left(1 + \frac{r}{4}\right)^{4 \cdot t}$$
where $P$ is principal, $r$ is annual nominal rate (decimal), and $t$ is tenure in years.

### 3.2 Fixed Deposit (Non-Cumulative — Monthly Income Payout)
For regular monthly income, banks pay discounted monthly interest (simple/discounted equivalent of quarterly compounding):
$$r_{\text{monthly\_eff}} = \left(1 + \frac{r}{4}\right)^{1/3} - 1, \quad \text{Monthly Gross Payout} = P \cdot r_{\text{monthly\_eff}}$$
- **Post-Tax Monthly Payout:** $\text{Gross} \times (1 - \tau)$, where $\tau$ is the user's effective marginal tax rate (including 4% Health & Education Cess if applicable).
- **Expectation Feasibility Check:** If `User Expected Monthly Income > Max Achievable Monthly Interest` on the given corpus without principal drawdown, the solver explicitly flags the yield ceiling and suggests:
  1. Splitting into a **Core Monthly-Payout FD** + **Bridge Ladder / Principal-Drawdown Schedule**, or
  2. Adjusting monthly expectation to realistic net yield.

### 3.3 Recurring Deposit (Indian Quarterly Compounding Convention)
Each monthly installment $M$ is compounded quarterly over its remaining months $m_k \in \{1, 2, \dots, N\}$:
$$A_{\text{RD}} = \sum_{k=1}^{N} M \left(1 + \frac{r}{4}\right)^{4 \cdot \frac{k}{12}}$$
- **Reverse RD Solver:** Given a post-tax target $T_{\text{net}}$ in $N$ months, binary/closed-form inversion computes the exact monthly installment $M$ such that:
  $$M \cdot N + \text{Interest}(M, r, N) \cdot (1 - \tau) = T_{\text{net}}$$

### 3.4 Multi-Goal Step-Up ("Increment Strategy") Solver
Given `monthly_savings`, `annual_step_up_pct`, and $G$ recurring goals $\{(name_i, cost_i, cadence\_years_i, inflation_i)\}$:
1. For each goal $i$ over a 5-year (60-month) planning horizon, compute inflation-adjusted target at each occurrence $y = c_i, 2c_i, \dots$:
   $$T_{i,y} = \text{cost}_i \cdot (1 + \text{inf}_i)^y$$
2. Solve required monthly RD contribution $M_i$ using the best policy-aligned bank RD rate for tenure $c_i$ years (accounting for tax slab $\tau$).
3. Compare $\sum M_i$ against Year-1 `monthly_savings` and stepped-up Year-$t$ savings $S_t = S_1 (1 + g)^{t-1}$:
   - **If Feasible ($\sum M_i \le S_1$):** Allocate surplus $(S_t - \sum M_i)$ to a **Wealth-Builder FD/RD Sweep Ladder** and recommend **Split-RDs** when any single RD installment is large (for partial emergency liquidity without breaking the full goal).
   - **If Deficit ($\sum M_i > S_1$):** Compute exact Year-1 shortfall and generate ranked **Increment Rescue Options** (deferring first multi-year goal using annual step-ups, trimming Year-1 recurring budget, or extending tenure).

---

## 4. System Architecture & Data Model

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    Browser / Mobile PWA Frontend                        │
│  • 1-Click Starter Cards + Progressive Disclosure (Mode A & Mode B)     │
│  • Existing FD/RD Portfolio & Maturity Alerts (/portfolio)              │
│  • Persistent Top-Right Logged-In Identity & Sign-Out Bar (all tabs)     │
│  • Optional Account & Role Management (/account: USER/SENIOR/ADMIN/SUPERADMIN)│
│  • SuperAdmin User Activity & Platform Summary Dashboard (/account)      │
│  • Multilingual i18n (English | हिन्दी | ಕನ್ನಡ) via static/i18n.js       │
│  • Rate Matrix & Alert Simulator (/rates) • Session History & Feedback  │
│  • 20-Point Launch Readiness (404, Meta, OG, Robots, Sitemap, DPDP)     │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ HTTPS / Same-Origin Fetch + CSRF Token
┌───────────────────────────────▼─────────────────────────────────────────┐
│             Python HTTP API Server (Security & RBAC Middleware)         │
│  • Signed HttpOnly Session Cookie (HMAC-SHA256) + CSRF Guard            │
│  • PBKDF2 Auth + Role-Based Access Control (ADMIN rate publishing)      │
│  • Sliding-Window Rate Limiter  • Strict Schema/Bounds Validator        │
│  • Security Headers (CSP, X-Frame-Options: DENY, nosniff, Referrer)     │
└──────┬──────────────────────┬───────────────────────┬───────────────────┘
       │                      │                       │
┌──────▼──────────┐  ┌────────▼───────────┐  ┌────────▼──────────────────┐
│ Deterministic   │  │ Portfolio, NLP &   │  │ SQLite Persistence Store  │
│ Math & Strategy │  │ Feedback Learner   │  │ • users & sessions        │
│ Solver          │  │ • 5D/1M maturity   │  │ • user_deposits           │
│ • FD / RD math  │  │   & reinvestment   │  │ • planner_requests        │
│ • Bank filter   │  │ • Goal text parser │  │ • strategy_responses      │
│ • TDS & DICGC   │  │ • EN/HI/KN guides  │  │ • rate_snapshots & alerts │
│ • Step-up goals │  │ • Per-user pref    │  │ • user_feedback & events  │
└─────────────────┘  └────────────────────┘  └───────────────────────────┘
```

```mermaid
flowchart LR
    U["Indian Saver / Senior / Admin (EN / HI / KN)"] --> UI["Browser UI (/ , /portfolio , /rates , /account)"]
    UI -->|"X-CSRF-Token + Signed Session Cookie"| API["VaultStep Security & RBAC Middleware"]
    API -->|"Validate bounds, tiers, selected_banks, lang"| SOLVER["Deterministic Math Engine (math_engine.py)"]
    API -->|"Maturity countdowns (5D/1M) & rollover plan"| PORT["Portfolio & Reinvestment Engine (portfolio.py)"]
    API -->|"Parse NL intent & adapt preferences"| AI["NLP & Feedback Learner (ai_layer.py)"]
    SOLVER -->|"Query slabs & policy stance"| RATES["Indian Bank Rates & RBI Policy (rates_policy.py)"]
    PORT --> RATES
    SOLVER -->|"Localized walkthrough & <details> steps"| I18N["Localized Action Guides (i18n.py)"]
    API <-->|"Parameterized SQLite WAL"| DB[("SQLite Store (db.py)")]
```

### Database Entity-Relationship Architecture

VaultStep persists **12 relational SQLite / LibSQL (Turso) tables**. Ownership separates cleanly into:
1. **Identity & Auth:** `USERS` ↔ `SESSIONS` (`sessions.user_id` FK nullable — guest traffic operates with `user_id = NULL`).
2. **Polymorphic Owner Key (`owner_key`):** Authenticated sessions attach `owner_key = "user:<id>"`, while guest sessions use `owner_key = "sess:<session_id>"`. When a guest logs in or registers, session deposits/preferences/plans are associated cleanly with the user without losing work.
3. **Catalog & Alerts:** `RATE_SNAPSHOTS` stores bank FD/RD rates seeded at startup; `RATE_ALERTS` tracks per-bank target thresholds; `NOTIFICATION_OUTBOX` records deduplicated maturity/rate alerts (`idx_notify_dedupe`).

```mermaid
erDiagram
    USERS {
        int id PK
        string username UK
        string display_name
        string role "USER | SENIOR | ADMIN | SUPERADMIN"
        string email
        string phone
        string notify_channel "IN_APP | EMAIL | WHATSAPP | SMS | ALL"
        string password_hash "PBKDF2-HMAC-SHA256"
        string created_at
    }

    SESSIONS {
        string session_id PK
        int user_id FK "nullable -> users.id"
        int consent_analytics
        string created_at
        string last_seen_at
    }

    LEARNED_PREFERENCES {
        string session_id PK
        string owner_key "user:id | sess:sid"
        string preferred_bank_tiers "JSON array"
        float liquidity_weight
        int safety_first
        int split_rd_preference
        string notes_summary
        string updated_at
    }

    PLANNER_REQUESTS {
        int id PK
        string session_id FK
        string owner_key "user:id | sess:sid"
        string mode "lump_sum | monthly_goals | natural_language"
        string prompt_text
        string input_payload "JSON"
        string created_at
    }

    STRATEGY_RESPONSES {
        int id PK
        int request_id FK
        string session_id FK
        string owner_key "user:id | sess:sid"
        string policy_stance
        string strategy_payload "JSON"
        string created_at
    }

    USER_FEEDBACK {
        int id PK
        string session_id FK
        string owner_key "user:id | sess:sid"
        int strategy_id
        string widget_area
        string rating "helpful | adjust"
        string reason_tag
        string comment
        string created_at
    }

    USER_DEPOSITS {
        int id PK
        string owner_key "user:id | sess:sid"
        string holder_name
        int holder_is_senior
        string bank_id
        string bank_name
        string deposit_type "FD | RD"
        float principal_or_monthly_inr
        float interest_rate_pct
        string start_date
        string maturity_date
        int auto_renew
        string notes
        string created_at
    }

    NOTIFICATION_OUTBOX {
        int id PK
        string owner_key "user:id"
        int user_id
        string channel "EMAIL | WHATSAPP | SMS"
        string recipient
        string event_type "MATURITY_5_DAY | MATURITY_1_MONTH | RATE_ALERT | TEST"
        string subject
        string message_body
        string delivery_status "SENT_LIVE | LOGGED_POC | FAILED"
        string provider_note
        string dedupe_key UK "unique per owner_key when non-empty"
        string created_at
    }

    RATE_SNAPSHOTS {
        int id PK
        string bank_id UK
        string bank_name
        string tier "PSU | PRIVATE | SFB"
        string tenure_label UK
        int tenure_months UK
        float fd_rate
        float senior_fd_rate
        float rd_rate
        float senior_rd_rate
        int is_special_tenure
        string updated_at
    }

    RATE_ALERTS {
        int id PK
        string session_id FK
        string owner_key "user:id | sess:sid"
        string bank_id
        string bank_name
        string direction "ABOVE | BELOW"
        float target_rate
        string status "ACTIVE | TRIGGERED"
        string triggered_message
        string created_at
        string triggered_at
    }

    ANALYTICS_EVENTS {
        int id PK
        string session_id
        string event_name
        string page_path
        string meta_json
        string created_at
    }

    EQUITY_HOLDINGS {
        int id PK
        string owner_key "user:id | sess:sid"
        string symbol
        string company_name
        string sector
        float quantity
        float avg_buy_price
        float current_price
        string buy_date
        string notes
        string created_at
    }

    USERS |o--o{ SESSIONS : "authenticates (user_id)"
    USERS ||--o{ USER_DEPOSITS : "owns (owner_key=user:id)"
    USERS ||--o{ EQUITY_HOLDINGS : "uploads (owner_key=user:id)"
    USERS ||--o{ NOTIFICATION_OUTBOX : "receives (owner_key=user:id)"

    SESSIONS ||--o| LEARNED_PREFERENCES : "adapts"
    SESSIONS ||--o{ PLANNER_REQUESTS : "submits"
    SESSIONS ||--o{ RATE_ALERTS : "configures"
    SESSIONS ||--o{ ANALYTICS_EVENTS : "records (with consent)"

    PLANNER_REQUESTS ||--|| STRATEGY_RESPONSES : "generates"
    STRATEGY_RESPONSES |o--o{ USER_FEEDBACK : "evaluates"
    RATE_SNAPSHOTS ||--o{ RATE_ALERTS : "matches (bank_id)"
```

> **Diagram Note — Guest vs. Authenticated Isolation:** Rows in `USER_DEPOSITS`, `LEARNED_PREFERENCES`, `PLANNER_REQUESTS`, `STRATEGY_RESPONSES`, `USER_FEEDBACK`, and `RATE_ALERTS` store an indexed `owner_key` (`user:<id>` when signed in; `sess:<session_id>` while browsing as guest) so logged-in users keep unified data across devices/sessions without exposing guest rows to other accounts.

### Core SQLite Tables (11 Total)
1. `users` — `id`, `username` (UNIQUE), `display_name`, `role` (`USER` / `SENIOR` / `ADMIN` / `SUPERADMIN`), optional `email`, `phone` (`+91`), `notify_channel`, `password_hash` (PBKDF2-HMAC-SHA256), `created_at`
2. `sessions` — `session_id` (UUID), `user_id` (optional FK), `created_at`, `last_seen_at`, `consent_analytics`
3. `user_deposits` — `id`, `owner_key` (`user:<id>` or `sess:<sid>`), `holder_name`, `holder_is_senior`, `bank_id`, `bank_name`, `deposit_type` (`FD` / `RD`), `principal_or_monthly_inr`, `interest_rate_pct`, `start_date`, `maturity_date`, `auto_renew`, `notes`, `created_at`
4. `learned_preferences` — `session_id`, `owner_key`, `preferred_bank_tiers` (JSON), `liquidity_weight`, `safety_first`, `split_rd_preference`, `notes_summary`, `updated_at`
5. `planner_requests` — `id`, `session_id`, `owner_key`, `mode` (`lump_sum` / `monthly_goals` / `natural_language`), `prompt_text`, `input_payload` (JSON), `created_at`
6. `strategy_responses` — `id`, `request_id`, `session_id`, `owner_key`, `strategy_payload` (JSON), `policy_stance`, `created_at`
7. `user_feedback` — `id`, `session_id`, `owner_key`, `strategy_id`, `widget_area`, `rating` (`helpful` / `adjust`), `reason_tag`, `comment`, `created_at`
8. `rate_snapshots` — `bank_id`, `bank_name`, `tier`, `tenure_label`, `tenure_months`, `fd_rate`, `senior_fd_rate`, `rd_rate`, `senior_rd_rate`, `is_special_tenure`, `updated_at`
9. `rate_alerts` — `id`, `session_id`, `owner_key`, `bank_id`, `bank_name`, `direction`, `target_rate`, `status`, `triggered_message`, `created_at`, `triggered_at`
10. `notification_outbox` — `id`, `owner_key`, `user_id`, `channel` (`EMAIL`/`WHATSAPP`/`SMS`), `recipient`, `event_type`, `subject`, `message_body`, `delivery_status`, `dedupe_key`, `created_at`
11. `analytics_events` — `id`, `session_id`, `event_name`, `page_path`, `meta_json`, `created_at` (stored only when user accepts analytics in cookie banner)

### User Management, RBAC & Session Lifecycle

VaultStep supports zero-friction **Guest Mode** alongside persistent authenticated accounts (`USER`, `SENIOR`, `ADMIN`, `SUPERADMIN`) managed via `/account`:

| Role | Bootstrap / Assignment | Permissions & Boundaries |
| :--- | :--- | :--- |
| **Guest (`sess:<sid>`)** | Automatic on first page load | Plans strategies, manages session portfolio/alerts; data migrates automatically if the user registers/logs in during that session. |
| **`USER`** | Self-registration or Admin role update | Saves & restores deposits, planner history, learned preferences, rate alerts, and Email/WhatsApp/SMS notification settings across logins under `owner_key=user:<id>`. |
| **`SENIOR`** | Self-registration or Admin role update | Same persistence as `USER`, plus automatic 60+ Senior Citizen rate tiers (`+0.50%`) and ₹1,00,000 Section 194A TDS awareness. |
| **`ADMIN`** | Invite code (`VAULTSTEP_ADMIN_CODE`) or Admin Console promotion | Publishes official bank rate shifts (`POST /api/admin/rates/update`), lists non-sensitive user metrics (`GET /api/admin/users`), updates non-SuperAdmin roles, deletes non-SuperAdmin accounts, and purges dormant guest sessions. Blocked (`403`) from demoting/deleting any `SUPERADMIN` or accessing `/api/superadmin/dashboard`. |
| **`SUPERADMIN`** | **First-user atomic bootstrap** (`count_admin_users() == 0`, no invite code needed inside SQLite `BEGIN IMMEDIATE`) or promoted by an existing `SUPERADMIN` | Full `ADMIN` capabilities + sole access to **SuperAdmin Platform & User Activity Dashboard** (`GET /api/superadmin/dashboard`) and `SUPERADMIN` role assignment; protected from demotion/deletion by secondary `ADMIN` users. |

**Cross-Tab Identity & Session Continuity Flow:**
1. **Top-Right Persistent Identity Bar:** Every HTML shell (`/`, `/portfolio`, `/rates`, `/account`, `/privacy`, `/terms`) renders `#global-user-bar` and `#global-logout-btn` at the top right, hydrated from `/api/session` and reactive to `English | हिन्दी | ಕನ್ನಡ` changes.
2. **Login / Register (`attach_user_to_session`):** Rotates `session_id` (mitigating session fixation), re-points all `owner_key = user:<id>` records (`planner_requests`, `strategy_responses`, `learned_preferences`, `rate_alerts`, `user_feedback`) plus any current guest items onto the new `session_id`, and merges `user_deposits`.
3. **Logout (`detach_user_from_session`):** Moves `owner_key = user:<id>` records onto an internal `owner-vault:<id>` anchor session (satisfying SQLite foreign keys while isolating private history from logged-out views) and issues a clean rotated guest `session_id` + `csrf_token`.
4. **Multi-Channel Notifications (`app/notifications.py`):** Captures optional `email` and `phone` (`+91` E.164 normalized) at registration or in `/account`, dispatches idempotent **5-day / 1-month maturity** and **triggered rate alerts** via live SMTP/webhooks when configured or logs cleanly into `notification_outbox` with one-click WhatsApp Web / `mailto:` actions.
5. **Pagination, Turso Persistence & Serverless Deployment (`api/index.py`, `app/turso_client.py`, `vercel.json`):** Server-side and UI pagination guard every multi-row view (`GET /api/rates`, `/api/portfolio`, `/api/notifications`, `/api/admin/users`, `/api/superadmin/dashboard`). For Vercel deployment, `api/index.py` wraps `VaultStepHandler` as a WSGI callable, automatically uses **Turso** (`VAULTSTEP_TURSO_URL` + `VAULTSTEP_TURSO_TOKEN`) via stdlib Hrana HTTP `/v2/pipeline` for durable SQLite persistence across cold starts (or `/tmp/vaultstep_data` fallback if Turso env vars are omitted), enables `; Secure` cookies + HSTS over HTTPS (`X-Forwarded-Proto`), and reads real client IP from `X-Forwarded-For`. *(Production checklist: set `VAULTSTEP_SESSION_SECRET`, `VAULTSTEP_ADMIN_CODE`, `VAULTSTEP_TURSO_URL`, and `VAULTSTEP_TURSO_TOKEN` in Vercel Environment Variables; `GET /api/health` confirms `"storage": "turso"`.)*

---

## 5. Security, Privacy (DPDP Act 2023) & Regulatory Compliance

1. **Zero-Trust Input Validation:** Strict type, range, and enum checks on all numeric fields (`amount` bounded `₹1,000`–`₹10,00,00,000`, `tax_slab` in `{0, 5, 10, 15, 20, 30}`, `step_up` `0%`–`50%`), string length caps, and HTML escaping (`html.escape`) on any echoed text to eliminate XSS.
2. **Session, Auth & CSRF Protection:**
   - Cryptographically random `session_id` signed with server-side HMAC-SHA256 secret stored in `HttpOnly; SameSite=Lax; Path=/` cookie.
   - Optional user accounts use `PBKDF2-HMAC-SHA256` (`310,000` iterations, random 16-byte salt, downgrade guard `>=100k`, common/breached password check, timing-safe dummy verification on unknown usernames), rotate `session_id` upon login/registration to prevent session fixation, support atomic first-user `SUPERADMIN`/`ADMIN` bootstrap when zero admins exist (subsequent `ADMIN` signups require `VAULTSTEP_ADMIN_CODE` or cryptographic per-install secret, zero hardcoded fallback secrets), and enforce RBAC (`ADMIN`/`SUPERADMIN` for `/api/admin/*`) plus per-owner deposit isolation (`owner_key`).
   - Defense-in-depth CSRF & Origin Guard: `Origin` / `Sec-Fetch-Site` same-origin enforcement + HMAC-bound `X-CSRF-Token` + `Content-Type: application/json` validation on every `POST` route.
   - **TOTP MFA, SuperAdmin Policy & Inactivity Auto-Logout:** RFC 6238 6-digit TOTP authenticator support (`/api/auth/mfa/setup`, `/api/auth/mfa/verify-setup`, `/api/auth/mfa/disable` requiring current TOTP code), SuperAdmin platform policy toggle (`off` / `optional` / `required` via `/api/superadmin/mfa-policy`), and server- + client-enforced inactivity auto-logout (`VAULTSTEP_IDLE_TIMEOUT_SECONDS`, default `900s`).
3. **SQL Injection & Path Traversal Prevention:** 100% parameterized `sqlite3` / Turso Hrana queries (`?` placeholders); WAL mode enabled locally; strict `Path.is_relative_to()` static asset confinement.
4. **HTTP Security & Isolation Headers:**
   - `Content-Security-Policy: default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`
   - `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Resource-Policy: same-origin`, `X-Permitted-Cross-Domain-Policies: none`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: geolocation=(), camera=(), microphone=(), payment=(), usb=()`, and `Cache-Control: no-store, no-cache, must-revalidate, private` + `Pragma: no-cache` on dynamic/API responses.
5. **Rate Limiting & Anti-Spoof IP Binding:** Bounded sliding-window throttling (`120 req/min` global, `30 req/min` on Admin APIs, and `8 req/min` per IP & per username on `/api/auth/login` and `/api/auth/register` returning HTTP `429`), binding `X-Forwarded-For` strictly behind trusted proxies (`VERCEL=1` or `VAULTSTEP_TRUST_PROXY=true`).
6. **India DPDP Act 2023 & CERT-In Alignment:**
   - Strict PAN (`[A-Z]{5}\d{4}[A-Z]`) and 12-digit UIDAI Aadhaar input rejection on free-text notes/prompts/comments (`HTTP 422`); masked `email` / `phone` (`ra***@...`, `+91******3210`) in `/api/admin/users` (`Data Minimisation`).
   - Explicit cookie/analytics consent banner before recording `analytics_events`.
   - Self-service **Right to Erasure** (`POST /api/account/delete` with password re-verification) alongside guest data clear (`POST /api/session/reset`).
   - CERT-In 2022 synchronized IST (`+05:30`, `ts_ist`) + UTC ISO-8601 structured audit logs (zero PII/secrets) covering auth, CSRF, Origin mismatches, rate limits, and Admin RBAC mutations.
7. **Regulatory Boundary (RBI / SEBI):** Positioned clearly as an **educational calculation simulator & public rate tracker**, not a SEBI Registered Investment Adviser or deposit-taking intermediary.

### Server-Side Observability, Logging & OpenTelemetry (`app/telemetry.py`)
1. **Structured Levels (`VAULTSTEP_LOG_LEVEL`):** Supports `DEBUG`, `INFO` (default), `WARNING`, `ERROR`, and `CRITICAL`:
   - `DEBUG`: Span latency metrics (`span=http.request duration_ms=...`), static asset timing, and `BaseHTTPRequestHandler` protocol traces.
   - `INFO`: Startup / Vercel cold-start configuration, API/HTML access summaries with duration (`ms`), and role-only auth lifecycle events (`auth.register`, `auth.login`, `auth.logout`).
   - `WARNING`: `4xx` responses (`401`/`403`/`422`/`429`), CSRF failures, rate-limit trips, failed login attempts (without usernames/secrets), and SMTP/webhook delivery errors.
   - `ERROR`: Unhandled `500` server exceptions with full stack traces (`_LOG.exception`).
2. **Format & Cloud Portability (`VAULTSTEP_LOG_FORMAT`):** Defaults to `text` locally and single-line `json` on Vercel (`VERCEL=1`), ready for Vercel Logs and Log Drains (Datadog, Grafana Loki, Axiom, Better Stack).
3. **W3C Trace Context + Optional OpenTelemetry SDK:** Every request parses incoming `traceparent` (`00-<trace_id>-<span_id>-01`) or generates a cryptographic `trace_id`/`span_id`, echoes `X-Trace-Id` + `traceparent` headers on responses, and injects both IDs into every log line automatically with zero pip dependencies. When `VAULTSTEP_OTEL_ENABLED=true` and `opentelemetry-sdk` is installed, spans also export via OTLP (`OTEL_EXPORTER_OTLP_ENDPOINT`).
4. **Zero-PII Logging Policy:** Never logs passwords, session cookies, CSRF tokens, invite codes, usernames/emails/phones, or Turso bearer tokens. `/api/health` exposes non-secret status under `"telemetry"`.

---

## 6. 20-Point Launch Readiness & Safety Checklist

Every item from the pre-launch web checklist is implemented as a real artifact/route in the POC:
1. **Custom 404 page** (`/any-missing-path` returns HTTP 404 with branded navigation)
2. **Meta title per page** (unique `<title>` across `/`, `/rates`, `/privacy`, `/terms`, `/thank-you`, `/404`)
3. **Meta description per page** (unique `<meta name="description">` per route)
4. **CTA above the fold** (primary "Create My Step-by-Step Plan" & 1-click starter goal cards visible immediately)
5. **Favicon set** (`/favicon.svg`, `/favicon-32x32.png`, `/apple-touch-icon.png`)
6. **Robots.txt file** (`/robots.txt`)
7. **Sitemap.xml** (`/sitemap.xml`)
8. **Open Graph image** (`/og-image.png` + `og:title`, `og:description`, `og:image`, `twitter:card`)
9. **Alt text on every image** (all `<img>` badges, icons, and OG/brand marks include descriptive `alt`)
10. **Mobile breakpoints** (`360px`, `480px`, `768px`, `1024px` responsive CSS grid)
11. **Sticky mobile CTA** (bottom sticky action bar on viewports `<= 768px`)
12. **Loading states** (skeleton/spinner states & disabled submit guards during API calls)
13. **Form error states** (inline field-level + summary error banners for invalid amounts/goals)
14. **Thank you page** (`/thank-you` after alert subscription or detailed feedback submission)
15. **Privacy policy page** (`/privacy` aligned with India's DPDP Act 2023)
16. **Terms and conditions** (`/terms` including DICGC & educational non-advisory disclosures)
17. **Cookie banner** (interactive Consent / Essential-Only banner persisted cleanly)
18. **Analytics installed** (privacy-safe first-party `/api/analytics` + session usage metrics)
19. **Real contact address** (transparent contact details in footer & `/terms`, `/privacy`)
20. **Compressed images** (compact zlib-compressed PNG assets & lightweight inline SVGs)

---

## 7. Google Play Store MVP Roadmap (Post-POC)

1. **Android Packaging:** Ship the mobile-responsive web app as a **Trusted Web Activity (TWA)** or **Flutter/React Native** client consuming the versioned FastAPI/REST backend.
2. **Data Pipeline Upgrade:** Replace seeded circular rates with a verified bank-circular ingestion pipeline + `"Last Verified"` audit log + FCM push notifications for rate hikes/cuts.
3. **Play Store Compliance:** Complete Google Play **Financial Features Declaration** (informational/calculator app vs. lending/investment execution) and **Data Safety** disclosure matching DPDP Act 2023.
4. **Phase 2 (Optional Regulated Integrations):** Integrate **RBI Account Aggregator (AA)** (via licensed FIU/TSP partner) to read existing user FDs/RDs with consent, and partner with RBI-regulated FD marketplaces for optional execution.
