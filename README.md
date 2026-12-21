# VaultStep — Indian FD, RD & Equity AI Wealth Planner

![Python](https://img.shields.io/badge/Python-3.13%2B-3776AB?logo=python&logoColor=white)
![Security](https://img.shields.io/badge/Auth-TOTP%20MFA%20%2B%20Passkeys-10B981)
![Compliance](https://img.shields.io/badge/Compliance-DPDP%202023%20%7C%20CERT--In-0F766E)
![Tests](https://img.shields.io/badge/Tests-43%20Passing-22C55E)

A security-hardened **Python 3.13 + SQLite/Turso** web app for Indian Fixed Deposit (FD), Recurring Deposit (RD), and Equity-to-FD wealth planning—with **TOTP MFA**, **WebAuthn Passkeys (Fingerprint)**, **DPDP Act 2023 compliance**, and a **domain-guarded AI Copilot**.

---

## Core Features

| Area | What It Does |
| :--- | :--- |
| **Lump-Sum & Step-Up Planners** | Mode A (Monthly Income vs. Growth Ladder) & Mode B (Salary Step-Up Multi-Goal Sinking Funds) with DICGC ₹5L bank splitting & inflation guardrails. |
| **Family Portfolio & Alerts** (`/portfolio`) | Track `Self`, `Spouse`, and `Parent 60+` deposits, 5-day/1-month maturity alerts, and AI reinvestment playbooks. |
| **AI Wealth Copilot** (`✨ Ask VaultStep AI`) | Proactive FD/RD/Equity Q&A, break-vs-hold math, Section 194A TDS checks, and `.xlsx`/`.csv` equity-to-FD bridge—locked to VaultStep's domain. |
| **Rates & Alerts** (`/rates`) | 12 Indian banks (PSU, Private, Small Finance), RBI policy context, and `+25/-25 bps` rate-shift simulator. |
| **MFA, Passkeys & RBAC** (`/account`) | TOTP Authenticator MFA, WebAuthn Fingerprint/Passkeys, SuperAdmin MFA policy (`off` / `optional` / `required`), and inactivity auto-logout. |
| **Multilingual & Cloud-Ready** | `English | हिन्दी | ಕನ್ನಡ` UI, Vercel Serverless (`api/index.py`), and Turso HTTP SQLite (`app/turso_client.py`). |

---

## Security & Architecture Overview

```mermaid
flowchart LR
    U[Browser / Mobile] -->|HTTPS + CSP + SameSite=Lax| S[VaultStep HTTP/WSGI Server]
    S -->|PBKDF2 + TOTP + WebAuthn| A[Auth & RBAC]
    S -->|Origin + X-CSRF-Token| G[Security & DPDP Guardrails]
    S -->|Domain-Locked Prompts| AI[AI Copilot Engine]
    S -->|Parameterized SQL| DB[(SQLite / Turso)]
```

- **Per-User Isolation**: All deposits, alerts, and history are scoped by `owner_key` with session rotation on login/logout.
- **DPDP Act 2023**: PAN/Aadhaar PII rejection, masked admin PII, explicit analytics consent, and self-service account erasure.
- **Rate Limiting Note**: `SlidingWindowRateLimiter` is in-memory per instance; on Vercel serverless, use a shared store (e.g., Upstash Redis) for global limits across cold starts, especially on unauthenticated compute endpoints (`/api/plan/feasibility`, `/api/plan/natural`, `/api/plan/lump-sum`, `/api/plan/monthly-goals`).

---

## Quick Start

```bash
# 1. Create virtual environment & install dependencies
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 2. Start the server
.venv/bin/python main.py
# Open http://127.0.0.1:8080

# 3. Run the test suite
.venv/bin/python -m unittest discover -s tests -v
```

---

## Documentation

- **[User Guide](docs/USER_GUIDE.md)** — Walkthrough of every screen, family portfolios, and Indian banking rules.
- **[Developer Guide](docs/DEVELOPER_GUIDE.md)** — Project structure, module breakdown, API contracts, and contributor checklist.
- **[Architecture & Security Spec](docs/ARCHITECTURE_AND_SPEC.md)** — Formulas, DB schema, MFA/WebAuthn, DPDP Act 2023, and telemetry.
