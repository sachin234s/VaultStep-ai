# UI redesign notes (branch feat/ui-redesign)

## Pages
- `/portfolio` (My Deposits): FD and RD only. Summary band, maturity runway, soonest-first expandable rows, "Add deposit" dialog, side rail with upcoming alerts and the DICGC check.
- `/equity` (My Equity): its own page for stock holdings (upload or sample). Equity value, unrealised gain or loss, mix against deposits, sector bar, expandable holdings, folded tax notes and monitoring. `/portfolio?tab=equity` redirects here.
- `/rates` (Bank Rates): bank-by-tenure matrix (6m, 1y, 2y, 3y, 5y) with the best rate per column marked; FD/RD, regular/senior and bank-type toggles; special-tenure offers folded away.
  - "Preview a rate change" is public and always a dry run (`POST /api/rates/simulate`, nothing saved, nobody notified).
  - Publishing (`POST /api/admin/rates/update`) is a separate admin-only panel with a confirmation tick.

## Languages
English, Hindi, Kannada. Every key exists in all three dictionaries in `static/i18n.js` (a test enforces it). Sentences written by the server (equity analysis, DICGC notes, maturity alerts) are matched and rebuilt from translations in `static/app.js` (`svText`); unmatched text shows as the server wrote it. Hindi and Kannada text needs native-speaker review.

## Security changes in this branch
- Public simulation can no longer change rates or send notifications.
- Public registration can no longer create ADMIN or SUPERADMIN accounts, and the API no longer returns the admin invite code.
- Tests: `tests/test_security_hotfix.py` covers these behaviours.

## Operating notes
- Static files are cached for 24 hours. Bump the `?v=` numbers in `app/pages.py` whenever `styles.css`, `i18n.js` or `app.js` change.
- Run locally without touching real data: `unset VAULTSTEP_TURSO_URL VAULTSTEP_TURSO_TOKEN; VAULTSTEP_DB_PATH=/tmp/vs-preview.db VAULTSTEP_CONTACT_EMAIL=support@vaultstep.in python main.py`
- Before merging any change, follow `docs/CR_CHECKLIST.md`.

## Planner: describe-it, voice, guardrails, goals (CR)

- **Describe it instead** is a two-step flow: `POST /api/plan/understand` (new, additive; builds and saves nothing) returns what was read from the text with `assumed` flags. The user sees "Here is what I understood", then edits their words or builds via the existing `/api/plan/natural`. The parser is rule-based (en/hi/kn words and digits). No LLM, and the UI does not claim "AI".
- **Guardrails** (`app/planner_guard.py`): requests must be about FD/RD planning. Prompt injection, scripts/SQL, secrets, and laundering/tax-evasion/fraud wording are refused. 422 bodies carry an additive `code` (`too_short`, `unsafe`, `off_topic`) and the UI shows a localized message. The copilot keyword guard matches whole words and shares the unsafe list.
- **Voice**: browser Web Speech API only. Opt-in button, hidden if unsupported, language follows the UI (en-IN/hi-IN/kn-IN), transcript goes into the text box for editing. A privacy note says the browser's speech service may send audio to its provider and VaultStep stores none. Approved header change: `Permissions-Policy: microphone=(self)` in `app/security.py`.
- **Goals**: builder starts with one goal, add up to 3 (button or chips), remove any, always keep one.
- Fixed: `_parse_indian_amount` crashed on stray commas.
- Planner results page (hero, captions, deposit cards, tune sheet, disclaimer) now fully localized (en/hi/kn); describe-it now keeps wizard state in step with the built plan and reads "5000 a month" as an income target.
- **"How this reaches your goal"** card on results: rule-based, built from the plan's own numbers (income met/short and why, growth gain, per-goal RD amount vs inflation-adjusted cost). Localized en/hi/kn. Amounts show lakh/crore words in hi/kn.
- **Describe-it goals**: the parser now reads any of travel, jewellery, gadgets, education, car, home, wedding (max 3), each with its own cost and cadence; "X a month" and Hindi/Kannada word order are understood. The wizard's goal rows are filled from what was built.
