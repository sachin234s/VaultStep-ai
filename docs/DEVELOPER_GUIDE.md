# VaultStep — Developer's Guide

This guide covers architecture internals, database schema, API contracts, security invariants, and extension workflows for developers contributing to **VaultStep**.

---

## 1. Runtime & Local Setup

VaultStep intentionally uses **Python 3.13 standard library + SQLite + vanilla HTML5/CSS3/ES6+** with zero external `pip` or `npm` dependencies.

```bash
# Run locally
python3 main.py

# Run full test suite (15+ unit, portfolio, RBAC, i18n parity & security tests)
python3 -m unittest discover -s tests -v

# Bytecode syntax check
python3 -m compileall -q app main.py tests
```

### Environment Variables
| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `VAULTSTEP_HOST` | `127.0.0.1` | Bind host for HTTP server |
| `VAULTSTEP_PORT` | `8080` | Bind port for HTTP server |
| `VAULTSTEP_DB_PATH` | `data/vaultstep.db` | SQLite database file path (WAL mode) |
| `VAULTSTEP_SESSION_SECRET` | Auto-generated in `data/.session_secret` | 32-byte HMAC-SHA256 secret for signing session cookies & CSRF tokens |
| `VAULTSTEP_ADMIN_CODE` | Auto-generated in `data/.admin_invite_code` | Invite secret required for subsequent `ADMIN` registrations after the first `SUPERADMIN`/`ADMIN` bootstrap |
| `VAULTSTEP_TRUST_PROXY` | `false` (`true` on `VERCEL=1`) | Controls whether `X-Forwarded-For` / `X-Real-IP` headers are trusted for rate limiting |
| `VAULTSTEP_TURSO_URL` | *(unset -> local SQLite)* | Optional Turso database URL (`libsql://...` or `https://...`) for persistent serverless SQLite on Vercel |
| `VAULTSTEP_TURSO_TOKEN` | *(unset -> local SQLite)* | Turso auth token paired with `VAULTSTEP_TURSO_URL` |
| `VAULTSTEP_SMTP_HOST` | *(unset -> POC outbox)* | Optional SMTP server host for live email notifications (`_PORT`, `_USER`, `_PASS`, `_FROM`) |
| `VAULTSTEP_WHATSAPP_WEBHOOK_URL` | *(unset -> POC outbox)* | Optional WhatsApp webhook URL for live WhatsApp delivery (`VAULTSTEP_WHATSAPP_TOKEN` optional Bearer token) |
| `VAULTSTEP_SMS_WEBHOOK_URL` | *(unset -> POC outbox)* | Optional SMS webhook URL for live SMS delivery (`VAULTSTEP_SMS_TOKEN` optional Bearer token) |
| `VAULTSTEP_GEMINI_API_KEY` | *(unset -> offline agents)* | Optional Gemini API key (`GEMINI_API_KEY` fallback) enabling `gemini-4-hydrogen` tool-calling & live `google_search` grounding |
| `VAULTSTEP_GEMINI_MODEL` | `gemini-4-hydrogen` | Optional Gemini Interactions model override |

---

## 2. Module Responsibilities

| Module | Responsibility | Key Invariant |
| :--- | :--- | :--- |
| [main.py](../main.py) | CLI entrypoint launching `ThreadingHTTPServer` | Configures structured logging & loads env |
| [app/config.py](../app/config.py) | Tax, TDS, DICGC (`₹5,00,000`), validation bounds, HMAC & invite secret loaders | Never commit `.session_secret` or `.admin_invite_code` |
| [app/telemetry.py](../app/telemetry.py) | Structured logging (`DEBUG`/`INFO`/`WARNING`/`ERROR`, JSON+IST), W3C `traceparent`, optional OTel | Never log PII, passwords, or tokens |
| [app/db.py](../app/db.py) | SQLite WAL / Turso Hrana router, auto-migrations, parameterized queries, session rotation | 100% `?`-parameterized SQL |
| [app/turso_client.py](../app/turso_client.py) | Zero-dependency Turso `/v2/pipeline` Hrana HTTP client (`sqlite3`-compatible interface) | Batched transactions & `IntegrityError` mapping |
| [app/security.py](../app/security.py) | PBKDF2 hashing, HMAC session/CSRF tokens, sliding-window rate limiters, validators | Constant-time `hmac.compare_digest` |
| [app/rates_policy.py](../app/rates_policy.py) | Seeded PSU/Private/SFB slabs, RBI policy profiles, rate-change simulator | Evaluates active `rate_alerts` on shifts |
| [app/math_engine.py](../app/math_engine.py) | Deterministic FD/RD compounding, reverse RD solver, TDS/DICGC checks, Mode A/B solvers | Zero LLM math; deterministic `₹` outputs |
| [app/portfolio.py](../app/portfolio.py) | Existing deposit maturity countdown (`5D`/`1M`), per-holder DICGC check, reinvestment planner | Scoped to `owner_key` |
| [app/notifications.py](../app/notifications.py) | Email SMTP, WhatsApp webhook, SMS webhook, and deduplicated POC outbox dispatcher | Deduplicated per `owner_key` + `dedupe_key` |
| [app/ai_layer.py](../app/ai_layer.py) | NL prompt intent parser, rationale generator, per-session feedback preference learner | Never bypasses `security.py` validation |
| [app/agent_engine.py](../app/agent_engine.py) | Zero-dep `.xlsx`/`.csv` parser, FD break-vs-hold, Equity-to-FD bridge & Gemini tool-calling copilot | Scrubs PAN/DP-ID/formulas; SEBI warning |
| [app/i18n.py](../app/i18n.py) | Server-side EN/HI/KN walkthrough & expandable deposit execution steps | Mirrors `lang` param (`en`/`hi`/`kn`) |
| [app/pages.py](../app/pages.py) | HTML5 shells, unique meta/OG tags, progressive-disclosure forms, custom 404 | Strict CSP (zero inline JS/CSS) |
| [app/server.py](../app/server.py) | Routing, auth/RBAC middleware, CSRF & Content-Type enforcement, SEO & static assets | Rotates `session_id` on login/register |
| [static/i18n.js](../static/i18n.js) | Client-side EN/HI/KN translation dictionary & `.lang-btn` handler | Parity tested against `app/pages.py` |
| [static/app.js](../static/app.js) | DOM rendering, Indian `en-IN` formatting, CSRF refresh, portfolio/account controllers | Escapes all dynamic text via `esc()` |

---

## 3. HTTP API Reference

All `POST` requests require:
1. Valid signed `vaultstep_sid` cookie (`HttpOnly; SameSite=Lax`)
2. Matching `X-CSRF-Token` header
3. `Content-Type: application/json` (payload ≤ `64 KB`)

### Auth & Session
- `GET /api/session` — Returns `csrf_token`, `current_user`, `has_admin`, `preferences`, `history`, `alerts`, `maturity_alerts`, `portfolio_summary`, `feedback_history`.
- `POST /api/auth/register` — Registers `USER`, `SENIOR`, `ADMIN`, or first-user `SUPERADMIN` (no invite code needed when `count_admin_users == 0`; afterward `ADMIN` requires `admin_invite_code` and `SUPERADMIN` requires promotion). Rotates `session_id` and returns updated `csrf_token`. Rate-limited (`8 req/min`).
- `POST /api/auth/login` — Verifies PBKDF2 password (timing-safe dummy hash on unknown user), rotates `session_id`, restores `user:<id>` planner history/preferences/alerts/deposits and merges guest records, returns updated `csrf_token`. Rate-limited (`8 req/min` per IP & per username).
- `POST /api/auth/logout` — Parks `user:<id>` records safely under an internal owner anchor session and issues a rotated clean guest `session_id` + `csrf_token`.
- `POST /api/session/reset` — DPDP Act 2023 erasure for current session & guest deposits.

### Planning & Feedback
- `POST /api/plan/lump-sum` — Mode A deterministic solver (`corpus_inr`, `expected_monthly_income_inr`, `horizon_months`, `tax_slab_pct`, `policy_stance`, `allowed_bank_tiers`, optional `selected_banks`, `lang`).
- `POST /api/plan/monthly-goals` — Mode B multi-goal step-up solver (allocates 100% of `monthly_savings_inr` across goal RDs + `surplus_allocation`).
- `POST /api/plan/natural` — Parses plain-English `prompt` into Mode A or Mode B, runs solver, persists history.
- `POST /api/feedback` — Stores rating/tag/comment and updates `learned_preferences` (`preferred_bank_tiers`, `liquidity_weight`).

### Portfolio, Rates & Alerts
- `POST /api/account/notifications` — Updates signed-in user's `email`, `phone` (`+91` normalized), and `notify_channel` (`IN_APP`/`EMAIL`/`WHATSAPP`/`SMS`/`ALL`).
- `GET /api/notifications?page=1&page_size=8` / `POST /api/notifications/test` — Returns paginated Email/WhatsApp/SMS `notification_outbox` log (`pagination`) and sends a test alert on demand.
- `GET /api/portfolio?policy=...&lang=...&page=1&page_size=6` — Evaluates KPIs & maturity/DICGC alerts across all user deposits, returns paginated `deposits` + `pagination`, and auto-syncs maturity notifications.
- `POST /api/portfolio` / `POST /api/portfolio/sample` / `POST /api/portfolio/delete` — CRUD scoped strictly to `owner_key` (`user:<id>` or `sess:<sid>`).
- `GET /api/rates?tier=...&page=1&page_size=12` — Lists paginated FD/RD slabs + `pagination` metadata.
- `POST /api/rates/simulate` — Simulates `delta_bps` (`-200..+200`) and evaluates `ACTIVE` rate alerts.
- `POST /api/admin/rates/update` — **RBAC Protected (`ADMIN`/`SUPERADMIN`, `403` otherwise)** official rate publisher.
- `GET /api/admin/users?page=1&page_size=10` — **RBAC Protected (`ADMIN`/`SUPERADMIN`)** lists paginated registered users, deposit counts, dormant session counts, and the active `admin_invite_code`.
- `GET /api/superadmin/dashboard?user_page=1&recent_page=1&page_size=8` — **RBAC Protected (`SUPERADMIN` only, `403` otherwise)** returns aggregate platform KPIs, paginated per-user activity breakdown (`user_pagination`), and paginated recent activity feed (`recent_pagination`).
- `POST /api/admin/users/role` / `delete` / `purge-dormant` — **RBAC Protected (`ADMIN`/`SUPERADMIN`)** update user roles (only `SUPERADMIN` can assign/modify `SUPERADMIN`), remove dormant/unwanted accounts (with self/superadmin guards), and purge dormant guest sessions.
- `POST /api/alerts` — Creates `ABOVE_OR_EQUAL` / `BELOW_OR_EQUAL` rate alert.

---

## 3A. User Management, RBAC & Multi-Channel Alerts (Developer Details)

### Role Hierarchy & Guards
- `VALID_ROLES = ("USER", "SENIOR", "ADMIN", "SUPERADMIN")` and `is_admin_role(role)` live in [app/security.py](../app/security.py).
- **Atomic First-User Bootstrap:** When `count_admin_users()` in [app/db.py](../app/db.py) is `0`, `validate_register_payload(..., allow_admin_bootstrap=True)` and `create_user_with_bootstrap()` (`BEGIN IMMEDIATE`) allow creating the initial `SUPERADMIN` or `ADMIN` without `VAULTSTEP_ADMIN_CODE`. Subsequent public `SUPERADMIN` registrations fail with `422`, and subsequent `ADMIN` signups require `VAULTSTEP_ADMIN_CODE` (also shown to logged-in admins in `GET /api/admin/users`) or promotion via `/api/admin/users/role`.
- **Privilege Boundaries in [app/server.py](../app/server.py):**
  - `ADMIN` and `SUPERADMIN` share `/api/admin/rates/update` and `/api/admin/users*` endpoints.
  - Only `SUPERADMIN` may access `GET /api/superadmin/dashboard`, assign the `SUPERADMIN` role, or demote/delete another `SUPERADMIN` (`403` otherwise).
  - Self-demotion and self-deletion are blocked with `422`.

### Owner-Scoped Persistence (`owner_key`) Across Login & Logout
- All user-owned tables (`user_deposits`, `planner_requests`, `strategy_responses`, `learned_preferences`, `rate_alerts`, `user_feedback`, `notification_outbox`) carry `owner_key` (`user:<id>` for authenticated accounts, `sess:<sid>` for guests).
- On login/registration, `attach_user_to_session()` rotates `session_id`, restores existing `user:<id>` rows onto the new session, preserves custom learned preferences, and promotes current guest records.
- On logout, `detach_user_from_session()` moves `user:<id>` rows onto an internal `owner-vault:<id>` anchor row in `sessions` (preventing foreign-key `ON DELETE CASCADE` loss) and issues a fresh empty guest `session_id` + `csrf_token`.
- On account deletion (`admin_delete_user()` or self-service `POST /api/account/delete` with password re-verification under **India DPDP Act 2023 Section 12**), all `user:<id>` rows across every table (including `notification_outbox`) are erased atomically.
- In `/api/admin/users`, `admin_list_users()` masks `email` and `phone` (`mask_email`, `mask_phone`) for data minimization.

### Notification Channels & Deduplication
- `_validate_contact_fields()` in [app/security.py](../app/security.py) validates optional `email` and normalizes 10-digit Indian mobiles (`[6-9]\d{9}`) to `+91...` E.164. Leaving `notify_channel` empty defaults to `ALL` if a contact is supplied or `IN_APP` otherwise.
- `sync_maturity_notifications_for_owner()` and `dispatch_triggered_rate_alerts()` in [app/notifications.py](../app/notifications.py) enforce `idx_notify_dedupe` (`UNIQUE(owner_key, dedupe_key)`) so 5-day (`URGENT_5_DAY`), 1-month (`NOTICE_1_MONTH`), and `RATE_ALERT` events notify once per channel without spamming on refresh.

---

## 4. Security Checklist for Contributors

1. **Never bypass `security.py`:** Every new endpoint must validate types, numeric bounds, enums, and string lengths via dedicated `validate_*` helpers, and reject PAN/Aadhaar PII (`contains_sensitive_indian_id`) on free-text storage fields.
2. **Preserve Session Rotation & Origin Guards:** Any privilege escalation (login, register) must call `attach_user_to_session` (rotating `session_id` and issuing a new `csrf_token`); `POST` routes inherit `is_same_origin_request` (`Sec-Fetch-Site` + `Origin`/`Host`) and CSRF verification automatically.
3. **Never interpolate SQL or hardcode secrets:** Always use `?` placeholders in `app/db.py`; never commit fallback admin codes or session keys (`app/config.py` generates cryptographic secrets dynamically when env vars are unset).
4. **Preserve Strict CSP:** Never add inline `<script>`, `onclick="..."`, or `style="..."` attributes in `app/pages.py` or `static/app.js`; use CSS classes and native HTML elements (`<progress>`, `<details>`).
5. **Preserve i18n Parity & PII Masking:** Every new `data-i18n` key added in `app/pages.py` must be added to `en`, `hi`, and `kn` in `static/i18n.js`; never print raw credentials, tokens, emails, or mobile numbers to logs.

---

## 5. Common Extension Tasks

- **Add a New Bank / Slab:** Append the bank metadata to `SUPPORTED_BANKS` and slabs to `SEED_RATES` in [app/rates_policy.py](../app/rates_policy.py); `VALID_BANK_IDS` in [app/security.py](../app/security.py) and bank checkboxes/dropdowns in [app/pages.py](../app/pages.py) derive automatically from `SUPPORTED_BANKS`.
- **Add a New Language:** Add a translation block in `DIC` in [static/i18n.js](../static/i18n.js), update `VALID_LANGUAGES` in [app/security.py](../app/security.py), and add localized branches in [app/i18n.py](../app/i18n.py) and [app/portfolio.py](../app/portfolio.py).
- **Testing HTTP Routes Without Sockets:** Use `_InMemoryHandler` in [tests/test_security_and_api.py](../tests/test_security_and_api.py) so integration tests run fast inside restricted sandboxes without binding TCP ports.

---

## 6. Vercel Deployment & GitHub Actions CI/CD

VaultStep runs identically on Vercel via the WSGI entrypoint [api/index.py](../api/index.py) + [vercel.json](../vercel.json):
- **Required Vercel Environment Variables (Production):**
  - `VAULTSTEP_SESSION_SECRET` — **Set a fixed 32+ char random secret** so HMAC-signed cookies & CSRF tokens verify cleanly across all serverless instances.
  - `VAULTSTEP_ADMIN_CODE` — Set a strong private admin invite secret (autogenerated cryptographically if unset locally/serverless, with zero hardcoded backdoors).
  - `VAULTSTEP_TRUST_PROXY` — Set `true` only behind a reverse proxy (enabled automatically on Vercel `VERCEL=1`; ignored locally so spoofed `X-Forwarded-For` headers cannot bypass rate limits).
  - `VAULTSTEP_TURSO_URL` & `VAULTSTEP_TURSO_TOKEN` — Connect a free **Turso** database (`libsql://...` + auth token) for **persistent multi-instance SQLite across all Vercel cold starts** using Python's stdlib (`app/turso_client.py`).
  - Optional notification gateways: `VAULTSTEP_SMTP_HOST`, `VAULTSTEP_WHATSAPP_WEBHOOK_URL`, `VAULTSTEP_SMS_WEBHOOK_URL`.
- **GitHub Repository Secrets (for `.github/workflows/ci-cd.yml`):**
  - `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` (when omitted, CI still runs tests, CSP checks, and WSGI smoke tests cleanly and skips the deploy step).
- **Local vs Serverless Storage:** Locally (`127.0.0.1:8080`), VaultStep uses persistent `data/vaultstep.db`. On Vercel (`VERCEL=1`), set `VAULTSTEP_TURSO_URL` + `VAULTSTEP_TURSO_TOKEN` for durable cloud persistence (`GET /api/health` reports `"storage": "turso"`). Without Turso env vars on Vercel, `/tmp/vaultstep_data/vaultstep.db` is used cleanly for ephemeral preview demos.
- **Serverless Latency Tuning (`bom1` + Batched Hrana):** `vercel.json` pins Python serverless execution to Mumbai (`bom1`) alongside India-based Turso instances; pure HTML routes and static assets execute without database roundtrips, and `TursoConnection.execute_batch()` + `connection_scope()` batch session reads and plan writes over persistent TLS keep-alive connections.
- **Stable Production Domain vs Preview URLs:** Vercel always assigns an immutable hash URL (`vault-step-<hash>-....vercel.app`) per deployment for rollback, while automatically updating your fixed Production alias (under **Vercel Dashboard -> Settings -> Domains**, e.g., `vault-step.vercel.app` or your custom domain) on every `vercel deploy --prod`. Bookmark/share the fixed Production domain rather than per-commit URLs, and optionally disable Vercel's built-in Git Ignored Build Step if using GitHub Actions `deploy-vercel` exclusively to avoid duplicate builds.

---

## 7. Server-Side Debugging, Log Levels & OpenTelemetry (`app/telemetry.py`)

VaultStep uses Python stdlib `logging` + W3C `traceparent` correlation with zero required external packages, plus an optional OpenTelemetry SDK hook.

### Log Level & Format Environment Variables
| Variable | Default | Options | Purpose |
| :--- | :--- | :--- | :--- |
| `VAULTSTEP_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` | Controls verbosity across `vaultstep.*` loggers |
| `VAULTSTEP_LOG_FORMAT` | `text` locally / `json` on Vercel | `text`, `json` | Single-line JSON on `stderr` for log aggregators vs human-readable console lines |
| `VAULTSTEP_OTEL_ENABLED` | `false` | `true`, `false` | Enables optional native `opentelemetry-sdk` span creation when installed |
| `OTEL_SERVICE_NAME` | `vaultstep-ai` | any string | Service identifier attached to OTLP resources |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | *(unset)* | URL | Optional HTTP OTLP collector endpoint (requires `opentelemetry-exporter-otlp-proto-http`) |

### Viewing & Debugging Logs Locally
1. Run with `DEBUG` logs (including per-request span timing and asset traces):
   ```bash
   VAULTSTEP_LOG_LEVEL=DEBUG python3 main.py
   ```
2. Run with structured single-line JSON logs locally to preview production output:
   ```bash
   VAULTSTEP_LOG_LEVEL=DEBUG VAULTSTEP_LOG_FORMAT=json python3 main.py
   ```
3. Every response includes `X-Trace-Id` and `traceparent` headers. Copy `X-Trace-Id` from browser DevTools Network tab (or pass `-H "traceparent: 00-<32hex>-<16hex>-01"` with `curl`) to filter exact matching log lines cleanly.

### Viewing & Debugging Logs on Vercel
1. Open **Vercel Dashboard -> Project -> Logs** (or run `vercel logs <deployment-url>` via Vercel CLI).
2. In Vercel Project Settings -> Environment Variables, set `VAULTSTEP_LOG_LEVEL=DEBUG` temporarily when diagnosing issues (`VAULTSTEP_LOG_FORMAT` automatically defaults to `json` when `VERCEL=1`), then redeploy or switch back to `INFO`.
3. Call `GET /api/health` to verify storage (`"sqlite"` vs `"turso"`) and telemetry state (`log_level`, `log_format`, `w3c_trace_context`, `otel_sdk_installed`, `otel_enabled`).
4. Notice what is Logged at Each Level:
   - `DEBUG`: `span=http.request duration_ms=...`, asset requests (`/favicon*`, `/styles.css`, `/app.js`)
   - `INFO`: Startup / cold-start banner, API/HTML access summaries, auth events (`auth.register`, `auth.login`, `auth.logout` with role only — never PII or secrets)
   - `WARNING`: `401`/`403`/`422`/`429` responses, CSRF rejections, rate-limit trips, SMTP/webhook delivery failures
   - `ERROR`: Unhandled `500` server exceptions with traceback

### Enabling Full OpenTelemetry OTLP Export (Optional)
Out of the box, VaultStep implements W3C Trace Context (`trace_id`, `span_id`, `X-Trace-Id`, `traceparent`) without external pip dependencies so Vercel cold starts stay fast. To export spans to Grafana Tempo, Honeycomb, Datadog, or Jaeger:
1. Add `opentelemetry-api`, `opentelemetry-sdk`, and `opentelemetry-exporter-otlp-proto-http` to `requirements.txt`.
2. Set `VAULTSTEP_OTEL_ENABLED=true`, `OTEL_SERVICE_NAME=vaultstep-ai`, `OTEL_EXPORTER_OTLP_ENDPOINT=https://<your-collector>/v1/traces`, and collector auth headers via `OTEL_EXPORTER_OTLP_HEADERS=Authorization=Basic%20...` (Grafana Cloud) or `x-honeycomb-team=<api-key>`.

---

## 8. Live Email (SMTP), WhatsApp & SMS Notification Setup

When notification gateway variables are omitted, VaultStep records all triggered alerts safely in the in-app **Notification Outbox** (`LOGGED_POC`). To enable live delivery:
- **Email (SMTP Relay — e.g. Gmail App Password, Brevo, or Resend):**
  - `VAULTSTEP_SMTP_HOST` (e.g. `smtp.gmail.com` or `smtp.resend.com`), `VAULTSTEP_SMTP_PORT=587`, `VAULTSTEP_SMTP_USER`, `VAULTSTEP_SMTP_PASS` (use an App Password, never your primary password), `VAULTSTEP_SMTP_FROM`.
- **WhatsApp & SMS Webhooks (`VAULTSTEP_WHATSAPP_WEBHOOK_URL`, `VAULTSTEP_SMS_WEBHOOK_URL`):**
  - VaultStep sends JSON `POST` requests (with optional `Authorization: Bearer <token>`):
    - WhatsApp: `{"channel": "whatsapp", "to": "+919876543210", "subject": "...", "message": "..."}`
    - SMS: `{"channel": "sms", "to": "+919876543210", "message": "<subject>: <body>"}` (capped at 320 chars)
  - Connect Twilio/Interakt/MSG91/Gupshup via a lightweight HTTP relay (such as a Cloudflare Worker, Pipedream, or Make webhook) that maps that JSON payload to your provider's API.
