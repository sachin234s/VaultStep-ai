# VaultStep tracked issues

Status: open unless marked. P = planner, S = security/platform, A = accounts. Add new items at the bottom of each list.

## Planner
- P-1 Goal names and cadence labels stay English in results and the understood card ("Annual Travel & Holidays", "1y"). Localize the catalogue names and the "every N years" label.
- P-2 Hindi and Kannada wording needs a native-speaker review (all `plnt_*`, `plnx_*`, `wiz_*`, `sv_*`, `rx_*`, `hold_*`, `eq_*` keys).
- P-3 Plural wording reads "deposit(s)", "bank(s)", "year(s)". Use proper plural forms per language.
- P-4 About 25 controls on the planner are under 32px tall (chips, footer links). Raise to 44px on touch.
- P-5 Voice input only tested with a stand-in speech API. Test on a real microphone in Chrome and Safari.
- P-6 Describe-it keeps at most 3 goals and drops the rest without saying so. Say it on the understood card.
- P-7 A tiny ₹20k slice can appear in the plan. Fix needs an engine change (protected module `math_engine.py`).
- P-8 Remaining English in rarely seen planner strings (bank-picker sheet body, some tune hints). Audit with the language scan.
- P-9 Planner and account pages have no automated language scan in CI. Add a test that flags untranslated text.

## Security and platform
- S-1 Rate limiting is per serverless instance. Needs a shared store.
- S-2 Cookie notice should be a clear DPDP opt-in for anything non-essential.
- S-3 Verify admin code rotation and that `VAULTSTEP_SESSION_SECRET` exists in both Vercel projects (owner action).
- S-4 Production footer shows a personal support email. Owner's choice; flagged.
- S-5 Check Section 112A / ₹1.25L tax copy and "AI-assisted" equity wording.
- S-6 Lighthouse and accessibility audit for all pages.
- S-7 Exact-value snapshot tests for the planner hero scenarios.

## Accounts
- A-1 Redesign in progress, see `docs/ACCOUNT_REDESIGN.md`.

- A-2: dead DB code/tables for MFA, passkeys, invites, email verification retained after step 4; purge via a planned migration.

- C-1 (compliance, medium): CERT-In directions (April 2022) expect ICT logs kept for 180 days within India. Vercel Hobby keeps runtime logs for about 1 hour. Option: log drain to an India-region store (needs Vercel Pro) or confirm the directions do not apply at this scale; then update the privacy notice's log wording.
- C-2 (compliance, low): Turso database region not confirmed. Record it and state data location in the privacy notice if required.
- C-3 (copy): Hindi and Kannada privacy/consent text needs a native-speaker review.
