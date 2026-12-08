# VaultStep — Real-Time Indian Bank FD & RD AI Strategy Planner (POC)

A zero-dependency, security-hardened Python 3.13 + SQLite + responsive HTML/CSS/JS Proof of Concept for Indian Fixed Deposit (FD) and Recurring Deposit (RD) planning, designed to be clear and effortless for everyday Indian savers.

## Key Capabilities
- **1-Click Starter Scenarios & Natural Language Planning:** Start instantly with preset goal cards or type plain-English prompts — either **lump-sum growth/income** (e.g. *"I have 10 lakh and need substantial gain in 3 years to buy jewellery and a car"*) or **monthly step-up goals** (e.g. *"I can save 35000 per month with 10% increment to buy jewellery every 3 years worth 5 lakh and travel every 1 year budget 1.2 lakh"*).
- **Mode A (Lump-Sum Income & Liquidity Ladder):** Splits a corpus across non-cumulative monthly-payout FDs, staggered liquidity ladder FDs, and optional interest-to-RD sweeps while checking yield ceilings.
- **Mode B (Monthly Increment & Multi-Goal Sinking Funds):** Allocates monthly savings + annual salary step-ups (`%`) across multi-cadence recurring goals (e.g., Travel every 1Y, Jewellery every 3Y) with goal inflation, post-tax gross-up, and Split-RD emergency liquidity.
- **Optional Specific Bank Picker:** Choose specific trusted banks (`SBI`, `Bank of Baroda`, `HDFC Bank`, `ICICI Bank`, `Ujjivan SFB`, `Equitas SFB`) or leave unchecked to auto-select peak rates across allowed bank tiers (`PSU`, `PRIVATE`, `SFB`).
- **Plain-Language Walkthrough & Expandable Execution Steps:** Every generated plan includes an easy-to-follow step-by-step action guide plus expandable (`<details>`) booking, payout, maturity, and Form 15G/15H steps on each deposit card.
- **Multilingual UI (`English | हिन्दी | ಕನ್ನಡ`):** Switch between English, Hindi, and Kannada in the header; both static UI copy and generated strategy walkthroughs/steps adapt immediately.
- **Indian Policy & Regulatory Guardrails:**
  - Quarterly compounding per Indian bank conventions
  - RBI Monetary Policy stance alignment (`RATE_CUT_EXPECTED`, `HOLD_NEUTRAL`, `RATE_HIKE_EXPECTED`)
  - Section 194A TDS thresholds (`₹50,000` regular / `₹1,00,000` senior citizens 60+)
  - DICGC `₹5,00,000` per-bank insurance cap alerts & auto-splitting
- **Rate Tracker & Alerts (`/rates`):** PSU, Private, and Small Finance Bank FD/RD slabs + live rate-shift simulator (`+25/-25 bps`) that triggers session alerts.
- **Adaptive Session & Feedback Loop:** Persists user requests, strategy outputs, and per-widget feedback (`helpful`, `prefer_psu`, `higher_liquidity`, `higher_yield`) to personalize upcoming plans.
- **Full 20-Point Launch & Security Checklist:** Custom 404, per-page meta & Open Graph tags, compressed PNG/SVG favicons & OG image, `robots.txt`, `sitemap.xml`, DPDP Act 2023 privacy policy & cookie consent, HMAC-signed `HttpOnly` sessions, CSRF tokens, rate limiting, and parameterized SQLite queries.

---

## User Guide (How to Use VaultStep)

### 1. Choose Your Language & Quick Guide
- Use **`English | हिन्दी | ಕನ್ನಡ`** in the top navigation bar at any time to switch the interface and strategy explanations.
- New to FD/RD rules? Expand **"New to Indian FD & RD rules? Tap for a 30-second plain-English guide"** right below the hero for quick explanations of DICGC ₹5L insurance, Monthly Income vs. Growth, Section 194A TDS, and Split-RDs.

### 2. Start in 1 Click or Enter Your Own Numbers
- **Fastest Start:** Click one of the three starter cards (*Earn Monthly Income from ₹10L*, *Save Monthly for Travel & Jewellery*, or *Safe PSU Monthly Income (₹15L)*) — or type your own sentence in the **"Ask in plain language"** box.
- **Mode A (Lump-Sum Income & Safety Ladder):** Enter your lump sum (or tap `₹2L`, `₹5L`, `₹10L`, `₹25L`), toggle between **Monthly Income** (with live realistic FD interest guide) and **Grow My Money** (full quarterly compounding), and pick your duration (`1 Yr`–`5 Yrs` quick chips).
- **Mode B (Monthly Savings + Increment Goals):** Enter your monthly savings (or tap `₹15k`–`₹75k`), expected annual raise `%`, and add recurring goals like *Travel every 1Y* or *Jewellery every 3Y*.
- **Optional Settings Panel:** Expand **"Optional: Choose Specific Banks, Tax Bracket, Senior Citizen & RBI Outlook"** to customize tax slab (`0%`–`30%`), Senior Citizen (`60+`) status, RBI interest rate trend, bank tiers, or specific banks.

### 3. Follow Your Step-by-Step Plan
- Read the **Plain-English Walkthrough** card at the top of the results to see how the deposits work together.
- Under **Recommended Deposit Split** or **Goal-Wise RD Plan**, click **"How to open & execute this step-by-step ▾"** on any card only when you want exact NetBanking/App booking instructions, payout options, maturity instructions, and Form 15G/15H reminders.
- Click a feedback button (*Helpful*, *Prefer Safer PSU Banks*, *Need More Liquidity*, *Want Higher Yield*) to tune future plans for your session.

### 4. Track Bank Rates & Alerts (`/rates`)
- Visit **Bank Rates & Alerts** to filter PSU, Private, and Small Finance Bank FD/RD rates, create custom rate alerts from the planner page, and test `+25/-25 bps` rate shifts in the simulator.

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
- [app/server.py](app/server.py) — HTTP routing, static/SEO serving, security middleware, and API handlers
- [app/math_engine.py](app/math_engine.py) — Deterministic FD/RD compounding, reverse RD solver, TDS/DICGC checks, and Mode A/B solvers
- [app/ai_layer.py](app/ai_layer.py) — Natural-language goal parser, rationale generator, and feedback preference learner
- [app/i18n.py](app/i18n.py) & [static/i18n.js](static/i18n.js) — English, Hindi (`hi`), and Kannada (`kn`) translations & step-by-step guides
- [app/rates_policy.py](app/rates_policy.py) — Seeded Indian bank FD/RD slabs, RBI policy context, and rate-shift simulator
- [app/security.py](app/security.py) — HMAC-SHA256 signed sessions, CSRF protection, rate limiting, and field validation
- [app/db.py](app/db.py) — Parameterized SQLite WAL persistence
- [app/pages.py](app/pages.py), [app/assets.py](app/assets.py), [static/styles.css](static/styles.css), [static/app.js](static/app.js) — Responsive UI & 20-point launch checklist assets
- [docs/ARCHITECTURE_AND_SPEC.md](docs/ARCHITECTURE_AND_SPEC.md) — Full Product, Security & Architecture Specification
- [tests/](tests/) — Unit, NLP/feedback, and HTTP/security integration tests
