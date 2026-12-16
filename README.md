# VaultStep — Real-Time Indian Bank FD & RD AI Strategy Planner (POC)

A zero-dependency, security-hardened Python 3.13 + SQLite + responsive HTML/CSS/JS Proof of Concept for Indian Fixed Deposit (FD) and Recurring Deposit (RD) planning, maturity tracking, and reinvestment guidance.

> **New to VaultStep?** Read the **[In-Depth User Guide](docs/USER_GUIDE.md)** for a complete, step-by-step walkthrough of every screen and Indian banking rule.
> For technical design & security controls, see the **[Product, Security & Architecture Spec](docs/ARCHITECTURE_AND_SPEC.md)**.

---

## Key Capabilities
- **1-Click Starter Scenarios & Natural Language Planning:** Start instantly with preset goal cards or type plain-English prompts — either **lump-sum growth/income** (e.g. *"I have 10 lakh and need substantial gain in 3 years to buy jewellery and a car"*) or **monthly step-up goals** (e.g. *"I can save 35000 per month with 10% increment to buy jewellery every 3 years worth 5 lakh and travel every 1 year budget 1.2 lakh"*).
- **Mode A (Lump-Sum Income & Liquidity Ladder):** Clear **Monthly Income** vs. **Grow My Money** toggle with realistic FD yield hints, `1 Yr`–`5 Yrs` duration chips, DICGC ₹5L bank splitting, and optional interest-to-RD sweeps.
- **Mode B (Monthly Increment & Multi-Goal Sinking Funds):** Allocates 100% of monthly savings + annual salary step-ups (`%`) across multi-cadence recurring goals (e.g., Travel every 1Y, Jewellery every 3Y) plus an explicit **Surplus Wealth & Emergency Buffer RD**, with goal inflation, post-tax gross-up, and Split-RD emergency liquidity.
- **Existing FD/RD Portfolio Tracker & Maturity Alerts (`/portfolio`):** Track existing family deposits (`Self`, `Spouse`, `Parent 60+`), receive **5-day urgent** & **1-month advance maturity alerts**, check per-holder ₹5L DICGC exposure, and view tailored **AI Reinvestment Strategies**.
- **User / Role Management & SuperAdmin Activity Dashboard (`/account`):** Optional PBKDF2-authenticated profiles supporting `USER`, `SENIOR` (+0.50% rates & ₹1L TDS), `ADMIN`, and first-user bootstrap `SUPERADMIN` (no invite code needed for the first administrator), alongside Guest mode. Logged-in users get a persistent top-right identity + Sign Out bar across every tab, preserved per-user planner history/preferences/alerts/deposits, and `SUPERADMIN` unlocks a platform & user-specific activity summary dashboard.
- **Multi-Channel Alert Delivery (`Email` / `WhatsApp` / `SMS`):** Optionally capture Email and Mobile (`+91`) during registration (or update on `/account`), select `EMAIL`, `WHATSAPP`, `SMS`, `ALL`, or `IN_APP`, automatically dispatch deduplicated 5-day / 1-month maturity reminders & triggered bank rate alerts (via live SMTP/webhook env vars or local POC Outbox + one-click WhatsApp/Email links).
- **Optional Specific Bank Picker & Expandable Booking Steps:** Filter across 12 supported Indian banks — **PSU** (`SBI`, `Bank of Baroda`, `PNB`, `Canara Bank`), **Private** (`HDFC Bank`, `ICICI Bank`, `Axis Bank`, `Kotak Mahindra Bank`), and **Small Finance Banks** (`Ujjivan SFB`, `Equitas SFB`, `Jana SFB`, `Suryoday SFB`) — and expand step-by-step NetBanking/App booking instructions (`<details>`) on any deposit card.
- **Multilingual UI (`English | हिन्दी | ಕನ್ನಡ`):** Switch between English, Hindi, and Kannada in the header; both UI copy and generated walkthroughs/reinvestment guides adapt immediately.
- **Rate Tracker, Alerts & Pagination (`/rates`, `/portfolio`, `/account`):** PSU, Private, and Small Finance Bank FD/RD slabs + rate-shift simulator/publisher (`+25/-25 bps`), with server + UI pagination across Bank Rates, Deposits Portfolio, Notification Outbox, Admin Users, and SuperAdmin Activity tables.
- **Agentic Wealth Copilot & Equity-to-FD Bridge (`/`, `/portfolio`):** Built-in zero-dep multi-agent Copilot (powered optionally by Gemini `v1beta/interactions` `gemini-4-hydrogen` + `google_search` grounding via `VAULTSTEP_GEMINI_API_KEY`, with a deterministic offline multi-agent fallback). Answers FD break-vs-hold math, checks Section 194A TDS / Form 15G-15H exposure, parses uploaded broker `.xlsx`/`.csv`/`.xls` share holdings (with automatic PAN/DP-ID scrubbing), evaluates STCG/LTCG tax harvesting + sector concentration, and suggests safe Equity-to-FD profit-sweep plans with an explicit SEBI non-advisory educational warning.
- **Vercel Serverless + Free Persistent Turso SQLite & GitHub CI/CD:** Includes [`api/index.py`](api/index.py) WSGI adapter, [`vercel.json`](vercel.json), zero-dep [`requirements.txt`](requirements.txt), zero-dependency Turso Hrana HTTP adapter ([`app/turso_client.py`](app/turso_client.py)) for persistent cloud SQLite across Vercel cold starts, and [`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml) with automated test/CSP checks & Vercel production deployment.
- **Full 20-Point Launch & Security Checklist:** Custom 404, per-page meta & Open Graph tags, compressed PNG/SVG favicons & OG image, `robots.txt`, `sitemap.xml`, DPDP Act 2023 privacy policy & cookie consent, HMAC-signed `HttpOnly` sessions, CSRF tokens, rate limiting, and parameterized SQLite queries.

---

## Documentation
- **[Complete User Guide (`docs/USER_GUIDE.md`)](docs/USER_GUIDE.md)** — Detailed walkthrough for new users, family portfolios, maturity alerts, roles, and Indian FD/RD rules.
- **[Developer's Guide (`docs/DEVELOPER_GUIDE.md`)](docs/DEVELOPER_GUIDE.md)** — Module breakdown, API contracts, environment config, contributor security checklist, and extension workflows.
- **[Product, Security & Architecture Spec (`docs/ARCHITECTURE_AND_SPEC.md`)](docs/ARCHITECTURE_AND_SPEC.md)** — Deterministic formulas, system & DB ER diagrams, SQLite schema, RBAC/security architecture, and Google Play Store MVP roadmap.

---

## Quick Start

```bash
python3 main.py
# Open http://127.0.0.1:8080
```

## Run Automated Tests

```bash
python3 -m unittest discover -s tests -v
```

## Project Structure
- [main.py](main.py) — CLI entrypoint starting the local server (`127.0.0.1:8080`)
- [api/index.py](api/index.py), [vercel.json](vercel.json), [requirements.txt](requirements.txt) — Vercel Python Serverless WSGI adapter & deployment routing config
- [.github/workflows/ci-cd.yml](.github/workflows/ci-cd.yml) — GitHub Actions CI/CD (syntax, 18+ unit/security tests, CSP/WSGI smoke test, and Vercel deploy)
- [app/server.py](app/server.py) — HTTP routing, RBAC, static/SEO serving, security middleware, and API handlers
- [app/math_engine.py](app/math_engine.py) — Deterministic FD/RD compounding, reverse RD solver, TDS/DICGC checks, and Mode A/B solvers
- [app/portfolio.py](app/portfolio.py) — Existing FD/RD portfolio enrichment, 5-day/1-month maturity alerts, and AI reinvestment planner
- [app/ai_layer.py](app/ai_layer.py) — Natural-language goal parser, rationale generator, and feedback preference learner
- [app/agent_engine.py](app/agent_engine.py) — Zero-dep `.xlsx`/`.csv` holdings parser, FD break-vs-hold solver, Equity-to-FD wealth bridge, and Gemini Interactions multi-agent copilot
- [app/i18n.py](app/i18n.py) & [static/i18n.js](static/i18n.js) — English, Hindi (`hi`), and Kannada (`kn`) translations & step-by-step guides
- [app/rates_policy.py](app/rates_policy.py) — Seeded Indian bank FD/RD slabs, RBI policy context, and rate-shift simulator
- [app/security.py](app/security.py) — PBKDF2 password hashing, HMAC-SHA256 signed sessions, CSRF protection, rate limiting, and field validation
- [app/db.py](app/db.py) & [app/turso_client.py](app/turso_client.py) — Parameterized SQLite WAL persistence locally + zero-dependency Turso Hrana HTTP SQLite persistence for Vercel serverless (`VAULTSTEP_TURSO_URL` / `VAULTSTEP_TURSO_TOKEN`)
- [app/telemetry.py](app/telemetry.py) — Structured `DEBUG`/`INFO`/`WARNING`/`ERROR` logging (`VAULTSTEP_LOG_LEVEL`, `VAULTSTEP_LOG_FORMAT`), W3C `traceparent`/`X-Trace-Id` request correlation, and optional OpenTelemetry OTLP export hook (`VAULTSTEP_OTEL_ENABLED`)
- [app/pages.py](app/pages.py), [app/assets.py](app/assets.py), [static/styles.css](static/styles.css), [static/app.js](static/app.js) — Responsive UI & 20-point launch checklist assets
- [tests/](tests/) — Unit, NLP/feedback, portfolio/RBAC, telemetry/logging, and HTTP/security integration tests

### Security & Indian Standards Compliance
- **OWASP ASVS Defense-in-Depth:** 310k-iteration PBKDF2-HMAC-SHA256 passwords + breached-password checks, dynamic cryptographic secrets (zero hardcoded admin codes), `Origin`/`Sec-Fetch-Site` + CSRF tokens, parameterized SQLite/Turso queries, strict CSP (`default-src 'self'`), `COOP`/`CORP`/`X-Frame-Options: DENY`, `no-store, private` API caching, bounded sliding-window rate limiting, and anti-spoof proxy IP binding (`VAULTSTEP_TRUST_PROXY`).
- **India DPDP Act 2023 & CERT-In Alignment:** Explicit analytics consent, PAN/Aadhaar PII rejection in free-text fields, masked admin user PII, self-service account erasure (`POST /api/account/delete`), and IST (`+05:30`) + UTC synchronized zero-PII security audit logging. See [docs/ARCHITECTURE_AND_SPEC.md](docs/ARCHITECTURE_AND_SPEC.md).

### Debugging & Observability
Run `VAULTSTEP_LOG_LEVEL=DEBUG python3 main.py` locally (or `VAULTSTEP_LOG_FORMAT=json`) to inspect trace-correlated server logs, verify telemetry status via `GET /api/health`, or view Vercel deployment logs in **Vercel Dashboard -> Logs**. See [docs/DEVELOPER_GUIDE.md](docs/DEVELOPER_GUIDE.md) and [docs/ARCHITECTURE_AND_SPEC.md](docs/ARCHITECTURE_AND_SPEC.md) for log levels, W3C tracing, the updated 12-table ERD, and optional OpenTelemetry SDK setup.
