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
