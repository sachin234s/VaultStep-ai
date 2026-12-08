# VaultStep — Real-Time Indian Bank FD & RD AI Strategy Planner (POC)

A zero-dependency, security-hardened Python 3.13 + SQLite + responsive HTML/CSS/JS Proof of Concept for Indian Fixed Deposit (FD) and Recurring Deposit (RD) planning.

## Key Capabilities
- **Mode A (Lump-Sum Income & Liquidity Ladder):** Splits a corpus across non-cumulative monthly-payout FDs, staggered liquidity ladder FDs, and optional interest-to-RD sweeps while checking yield ceilings.
- **Mode B (Monthly Increment & Multi-Goal Sinking Funds):** Allocates monthly savings + annual salary step-ups (`%`) across multi-cadence recurring goals (e.g., Travel every 1Y, Jewellery every 3Y) with goal inflation & post-tax gross-up.
- **Indian Policy & Regulatory Guardrails:**
  - Quarterly compounding per Indian bank conventions
  - RBI Monetary Policy stance alignment (`RATE_CUT_EXPECTED`, `HOLD_NEUTRAL`, `RATE_HIKE_EXPECTED`)
  - Section 194A TDS thresholds (`₹50,000` regular / `₹1,00,000` senior citizens)
  - DICGC `₹5,00,000` per-bank insurance cap alerts & auto-splitting
- **Rate Tracker & Alerts (`/rates`):** PSU, Private, and Small Finance Bank FD/RD slabs + live rate-shift simulator (`+25/-25 bps`) that triggers session alerts.
- **Adaptive Session & Feedback Loop:** Persists user requests, strategy outputs, and per-widget feedback (`helpful`, `prefer_psu`, `higher_liquidity`, `higher_yield`) to personalize upcoming plans.
- **Full 20-Point Launch & Security Checklist:** Custom 404, per-page meta & Open Graph tags, compressed PNG/SVG favicons & OG image, `robots.txt`, `sitemap.xml`, DPDP Act 2023 privacy policy & cookie consent, HMAC-signed `HttpOnly` sessions, CSRF tokens, rate limiting, and parameterized SQLite queries.

## Quick Start

```bash
python3 main.py
# Open http://127.0.0.1:8080
```

## Run Automated Tests

```bash
python3 -m unittest discover -s tests -v
```

See [docs/ARCHITECTURE_AND_SPEC.md](docs/ARCHITECTURE_AND_SPEC.md) for the full Product, Security & Architecture Specification.
