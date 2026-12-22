# Roles, permissions and key management (proposal, 21 Dec 2026)

## Findings in the current code
1. Role checks are scattered string compares (`is_admin_role(...)`, `role == "SUPERADMIN"`). Easy to miss one when adding a feature.
2. Bug: the copilot live-search check compares the role to lowercase `"superadmin"`; roles are stored uppercase, so SuperAdmin never gets server-key search. (Fails closed, so not exploitable, but broken.)
3. "SENIOR" is a role, but it is really a tax profile; self-declared, and it changes rates and the TDS threshold.
4. Any ADMIN can change roles, delete users, and publish live rates. No MFA re-check. No audit trail beyond log lines.
5. Admin onboarding relies on one shared, non-expiring code.
6. TOTP secrets are stored in plain text in the `users` table. A database leak would let an attacker generate valid codes.
7. Server Gemini key use has no per-user cost cap.

## Roles
Permissions only: `USER`, `ADMIN`, `SUPERADMIN`. Senior becomes a profile flag (`profile.senior`) set by the user. Existing SENIOR rows migrate to role USER with senior on.

## Permission matrix (one table in code, one `require("permission")` helper)
| Capability | USER | ADMIN | SUPERADMIN |
|---|---|---|---|
| Run plans, manage own deposits, own alerts, export/erase own data | yes | yes | yes |
| Copilot with own Gemini key (BYOK) | yes | yes | yes |
| Copilot live search on the server key | no | no | yes, daily cap |
| Preview a rate change | yes | yes | yes |
| Publish live rates | no | with MFA verified in last 10 min | yes (MFA required when policy is on) |
| View user directory (name, role, status, last active; no money) | no | yes | yes |
| Change a role USER to/from ADMIN | no | no | yes |
| Delete a user | no | USER accounts only | yes (not the last SuperAdmin) |
| Purge dormant guest sessions | no | yes | yes |
| Platform aggregates (counts only) | no | yes | yes |
| Audit log, MFA policy, create admin invites | no | no | yes |

Every privileged action (allowed or denied) writes one audit row: actor, action, target, time, hashed IP. Rows are append-only; SuperAdmin can read them.

## Key and secret strategy
| Secret | Who holds it | Where it lives | Rules |
|---|---|---|---|
| Session secret, Turso token, SMTP, WhatsApp token, server Gemini key | Owner only | Vercel env, separate values per project | Never in DB, UI, logs or git. Startup logs which are missing, never values. Rotation steps documented; rotating the session secret signs everyone out. |
| Bootstrap code (first SuperAdmin) | Owner | Vercel env | Works only while zero SuperAdmins exist; then disabled. |
| Admin invite | A specific person | DB as SHA-256 hash + email | Created by SuperAdmin, single use, 48h expiry, shown once, revocable, audited. |
| User's own Gemini key (BYOK) | That user | Browser session storage only | Sent per request over TLS, never stored or logged server-side, cleared on sign out. Format-checked. |
| TOTP secret | That user | DB, encrypted (key derived from session secret) | Encrypt at rest; migrate existing rows on next login. |
| Passkeys | That user | Public key only on server | Already safe; add device names and revoke. |

## Build order (each its own commit with tests)
1. Permission table + `require()` helper, fix the lowercase bug, move every endpoint onto it. No behaviour change otherwise.
2. Senior as profile flag (migration).
3. Audit log table and writes; admin directory without money fields.
4. Invites; bootstrap code limited to first SuperAdmin.
5. Rate publish MFA re-check; daily cap on server-key search.
6. TOTP secret encryption with migration.
7. Active sessions and "sign out everywhere", data export, email/phone verification.

## Decisions (21 Dec 2026)
- Rate publish: SuperAdmin, or Admin with fresh MFA (the MFA re-check lands in build step 5; until then Admin can publish as before).
- Server Gemini key: SuperAdmin only, with a daily cap (cap lands in step 5).
- Admin manages ordinary accounts only; roles are changed by SuperAdmin only.

## Progress
- Step 1 done: `PERMISSIONS` table, `has_permission`, `can_delete_user` in `app/security.py`; directory, dashboard, rates, role change, delete, purge and copilot server-key checks now use them. Fixed the lowercase "superadmin" bug. Behaviour changes: an Admin can no longer change roles or delete Admin/SuperAdmin accounts; the admin table greys out those actions. Tests: `tests/test_rbac.py`.

## Chatbot access and key misuse (added 21 Dec 2026)
Requirement: a signed-in user can ask the chatbot questions and get support on VaultStep topics (FD/RD, tax on deposits, DICGC, using the app). Guests keep the built-in rule-based answers only.

### How misuse could happen, and the control for each
| Misuse | Control |
|---|---|
| Chatbot used as a free general-purpose AI (off-topic, homework, code) | Topic guard before any model call (same guard as the planner, extended with support topics); model system prompt limited to VaultStep topics; refuse and do not call the model when off-topic. |
| Prompt injection to leak data, keys or admin text | Unsafe-pattern block; model never receives keys, session ids, other users' data or admin code; model output is shown as plain text only. |
| Cost abuse of the server key | Per-user daily quota and per-minute limit; global daily budget with a kill switch; SuperAdmin-only server key for live search (decided). |
| Server used to test stolen keys (key oracle) | Limit key submissions per account and per IP; a rejected key counts as a strike; temporary lock after repeated bad keys; no detail in error text about why Google refused it. |
| Own key leaked from the browser (XSS, shared computer) | Keep in session storage only (cleared on sign out and tab close); strict CSP already blocks inline scripts; never put it in URLs, logs or error reports; never store server-side. |
| Key echoed in logs, traces or audit | Request body fields named key/token/password are redacted before logging; test asserts it. |
| Account takeover then chatbot abuse | Quotas are per account; sign-out-everywhere and audit log; MFA for admins. |
| Shared or resold accounts | Quota and rate limits per account; unusual volume flags the account for SuperAdmin review. |

### Key model (needs your confirmation)
- Default for signed-in users: no personal key needed. The chatbot answers from the built-in engine, and uses the server model within a small daily quota per user.
- Optional: a user may add their own Gemini key to lift the quota; the key stays in their browser only.
- Every chatbot call (not the text, only user id, time, topic result, model used, tokens) is counted so quotas and misuse alerts work.

### Build additions
- Step 5 becomes: rate-publish MFA, server-key quota and kill switch, chatbot quotas, key-attempt limiter, log redaction test.

## Decisions added (chatbot quota)
- Chatbot for signed-in users: free quota on our server key, **10 AI answers/day** per normal signed-in user; an optional own Gemini key (BYOK, never stored) lifts the quota. Guests keep rule-based answers only. Build in step 5 (quota counters per user, per-minute limit, global budget kill switch).

## Progress: step 2 done — "60+" is a profile flag
- `users.is_senior` column; existing `role='SENIOR'` rows migrate to `USER` + `is_senior=1` (runs on existing DBs too). SENIOR removed from `VALID_ROLES`; legacy `role:"SENIOR"` payloads map to USER + flag.
- `POST /api/account/profile {is_senior: bool}`; registration has a "I am 60 or older" checkbox; flag pre-ticks the senior toggle on saved-plan forms. It grants no permission and the maths still uses the per-request senior flag.
- Follow-up: pre-tick the guided planner wizard toggle from the profile; add a profile toggle in the account page.

## Progress: step 3 done — audit log, no per-user money
- New table `admin_audit_log` (time, actor, role, action, target, short detail). Written for rates.publish, users.change_role, users.delete, guests.purge only after the action succeeds; refused attempts are not logged yet. Never stores passwords, codes, keys or amounts.
- Shown to SuperAdmin in the dashboard ("Admin action log"). Retained after user erasure as a security record (classified in the erasure test).
- Per-user rupee totals removed from the server query; recent-activity lines no longer show deposit amounts (aggregate portfolio total remains).
- Open: log refused/403 attempts; planner prompt text still appears in SuperAdmin "recent activity" (review for DPDP minimisation).

## Progress: step 4 done — email verification + per-person email-bound admin invites
- `users.email_verified`; changing the saved email resets it. Verification: 6-digit code emailed (hashed at rest, 15 min expiry, 5 attempts, 60s resend cooldown, DB-enforced so it works across serverless instances). The code is never returned by the API.
- `admin_invites`: token hashed (SHA-256), bound to ONE email, single use, 48h expiry, SuperAdmin can revoke; new invite for same email replaces the old one. The token is delivered only by email to that address. Redeem (`POST /api/account/redeem-invite`) needs a signed-in USER whose email is verified AND equals the invite email; promotes to ADMIN atomically. Wrong attempts are rate-limited and audited (`invite.redeem_failed`).
- Public registration can no longer create ADMIN at all (shared admin code now only matters for the first SuperAdmin). SuperAdmin invites are not possible.
- If the email can't be sent, no invite is created and the API says so (503). **Requires SMTP on each Vercel project: `VAULTSTEP_SMTP_HOST`, `VAULTSTEP_SMTP_PORT` (587), `VAULTSTEP_SMTP_USER`, `VAULTSTEP_SMTP_PASS`, `VAULTSTEP_SMTP_FROM`.** Without it, verification and invites are unavailable by design.
- Open: gate email alerts on verified email; password reset by verified email; phone verification; per-instance limiter (S-1) is not relied on for these flows.

## Runbook: lost SuperAdmin credentials (operator only)
`scripts/manage_users.py` (`list`, `create-superadmin NAME`, `reset-password NAME`). Run on your own computer with the target database's `VAULTSTEP_TURSO_URL` / `VAULTSTEP_TURSO_TOKEN` exported in that terminal session (copy from the Vercel project; never commit or paste them). It shows the target database host and requires typing YES, then prompts for the password with hidden input. A reset also turns MFA off and ends the account's sessions. Use it deliberately: it can touch production.

## Update (auth redesign step 4)
Roles: USER, SUPERADMIN. All admin capabilities (directory, delete, purge guests, rate publish, dashboard, approve, suspend, approval switch, server AI key) are SuperAdmin-only. See AUTH_REDESIGN.md.
