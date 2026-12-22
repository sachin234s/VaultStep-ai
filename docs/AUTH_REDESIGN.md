# Auth redesign: Google sign-in, owner approval, two roles

Decisions (Dec 2026): replace sign-up/login with Google; sachin234s@gmail.com is the SuperAdmin; new users give consent + basic details and wait for SuperAdmin approval (switchable); roles are USER and SUPERADMIN only; old password accounts are retired (not linked).

## Flow
1. `GET /auth/google/start` -> server stores single-use state/nonce/PKCE verifier (bound to the browser session, 10 min) -> redirect to Google.
2. `GET /auth/google/callback` -> consume state (must match session) -> exchange code at Google's token endpoint (TLS, client secret) -> validate iss, aud, exp, nonce, `email_verified` -> find/create user by Google `sub`.
3. Status machine: PENDING_CONSENT -> (user: consent + profile) -> PENDING_APPROVAL -> (SuperAdmin) ACTIVE or DECLINED. SUSPENDED / RETIRED can do nothing. If approval mode is off, or the user is the owner, consent goes straight to ACTIVE.
4. Default-deny gate on every API: non-ACTIVE users reach only: session, profile/consent, logout, privacy (erasure/export).
5. Approval email goes to the SuperAdmin with a link to the app (never one-click approve). Decision happens in the signed-in Admin tab (POST + CSRF). Users get an email on approve/decline.

## Config (per Vercel project; never commit)
`VAULTSTEP_GOOGLE_CLIENT_ID`, `VAULTSTEP_GOOGLE_CLIENT_SECRET` (Sensitive), `VAULTSTEP_PUBLIC_URL` (e.g. https://vault-step-ph2.vercel.app, no trailing slash), `VAULTSTEP_SUPERADMIN_EMAIL`. Redirect URI to register in Google: `<PUBLIC_URL>/auth/google/callback`. Staging and production use separate OAuth clients.

## Security notes
- Key by `sub`, not email. Redirect base from config, not the Host header. Token comes only from Google's endpoint (no browser-supplied tokens).
- Only the first verified sign-in with the configured email becomes SUPERADMIN, and only while no active SUPERADMIN exists. Protect that Google account with a passkey/2-step sign-in. Break-glass: scripts/manage_users.py.
- Rates publish (later step): SuperAdmin + fresh Google re-login (prompt=login, max_age=0) within 10 minutes.
- Data collected: display name, email (from Google), language, tax slab, 60+ flag, optional phone. No PAN/Aadhaar. No profile photo stored.
- Retired legacy accounts keep their data until a SuperAdmin purge (DPDP retention note to be set).

## Build steps
1. DONE: `app/google_auth.py`, schema (google_sub, status, consent_at, approved_*, language, tax_slab, oauth_flows), user lifecycle + approval functions, permissions, tests.
2. Routes: start/callback, session user fields, status gate, consent/profile endpoint, approval + suspend + mode endpoints, emails, audit.
3. UI: Continue with Google, consent/profile screen, pending screen, Admin tab (queue, users, approval switch), en/hi/kn.
4. Cleanup: remove password login/register, MFA, passkeys, invites, email-code verification, ADMIN role, shared admin code; update tests.
5. UBAC test sweep (cross-user access), rate publish re-auth, privacy/DPDP copy, docs.

## Progress
- Step 2 done: /auth/google/start + /callback, waiting identity (sessions.pending_user_id), POST /api/account/consent, SuperAdmin decision/suspend/approval-switch endpoints (audited, emails), password flows return 410 once Google is configured, Google accounts erase by typing their email. UI is step 3.
- Step 3 done: Continue with Google button, consent/profile screen, waiting/declined/paused screens, SuperAdmin approvals queue + approval switch + suspend/reinstate, en/hi/kn (acc4_*). Assets css v34 / i18n v35 / app v56.

## Step 4 (done): legacy auth removed
- Removed password register/login, MFA (TOTP), passkeys, invites, email-code verification, ADMIN role and the shared admin code: routes, UI and tests. Retired routes return 404.
- Roles are USER and SUPERADMIN only. Roles cannot be changed from the UI; the owner email regains SUPERADMIN on Google sign-in.
- SuperAdmin user table now has Suspend/Reinstate and a two-step Delete.
- Alerts email is locked to the Google account email; erasure is confirmed by typing the account email.
- `scripts/manage_users.py` is the break-glass CLI: list, approve, reinstate, approval on|off, restore-owner EMAIL (shows target DB host, requires typing YES).
- DB tables/functions for MFA, passkeys, invites and email verification are intentionally retained (unreachable); purge later as a deliberate migration.
- Next (step 5): fresh Google re-login for rate publish, UBAC sweep, DPDP copy.

## Fix: unexpected sign-outs
- Session signing key is now derived from shared Vercel secrets when VAULTSTEP_SESSION_SECRET is unset, so all serverless instances agree. Still recommended: set VAULTSTEP_SESSION_SECRET (long random) on staging and production.
- Idle timeout is now real inactivity: any request refreshes the session; only a 15 minute gap signs out.

## Fix: server AI key scope
- The server Gemini key (VAULTSTEP_GEMINI_API_KEY) is used only for SuperAdmin requests. Signed-in users use their own key (BYOK, which now really is used); guests get the deterministic local engine. Previously any visitor spent the server key and BYOK keys were ignored.

## Deployment hygiene (prod project vault-step-ai)
- Production secrets (Turso URL/token, session secret) must be scoped to Production only; preview builds disabled in the prod project (staging project vault-step-ph2 builds feat/ui-redesign).

## Step 5 (done): re-login for rate publish, isolation sweep, DPDP
- `POST /api/admin/rates/update` needs SuperAdmin AND a fresh Google re-login within 10 minutes (`sessions.reauth_at`, additive column). `/auth/google/start?fresh=1` asks Google for `prompt=login&max_age=0`; the callback only accepts it when the ID token's `auth_time` is within 5 minutes, then returns to `/rates?reauth=ok|failed`. Without it the API returns 401 `{"code":"reauth_required"}`. `/api/session` exposes `reauth_fresh` (SuperAdmin only).
- UBAC sweep test covers deposits, alerts, plans, feedback, equity, notifications, preferences, sign-out and sign-back-in. Fix: feedback can only reference your own plan (`strategy_id` of someone else's plan is dropped).
- `GET /api/account/export` (signed in, rate-limited) downloads everything kept about the account as JSON, without internal keys (DPDP right to access).
- Privacy notice rewritten (en/hi/kn): data kept, purposes, processors (Google, Vercel, Turso, Brevo, Gemini with own key), retention, rights incl. nomination and Data Protection Board, 90-day grievance reply (DPDP Rules 2025, Rule 14). Consent asks for 18+ and links the notice.
