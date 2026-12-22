# Accounts page: review and redesign plan

## What exists today
One long page: session banner, Sign in and Create account side by side, notification settings with an outbox table, DPDP erasure, MFA (TOTP), passkeys, then SuperAdmin dashboard and Admin user table, all on the same page. About 45 translated keys; most labels, the tables and all admin text are English only.

## Problems found
1. Sign-in and registration are shown together, plus a role picker, invite-code box and six notification options at registration. A first-time visitor sees about 20 fields.
2. "Role" mixes permissions (USER/ADMIN/SUPERADMIN) with a personal tax profile (SENIOR). SENIOR is self-declared and changes rates (+0.50%) and the TDS threshold with no check.
3. Email and phone are never verified, yet the app can send alerts to them. Anyone can enter someone else's number.
4. No password reset or recovery path.
5. Security settings (MFA, passkeys) and privacy (erasure) are buried inside the notification panel or hidden.
6. Admin and SuperAdmin tools share the page with everyday settings.
7. Tables are not mobile friendly; most of the page is English only.

## Target design (laptop first, phone second)
- Signed out: one card, "Sign in" with a quiet "Create account" switch. Registration asks only username, password and optional display name. Everything else is set up later.
- Signed in: a left menu on laptop (tabs on phone) with Profile, Alerts, Security, Privacy, and Admin (only for admins).
  - Profile: name, "I am 60 or older" toggle (a profile setting, not a role).
  - Alerts: channels with verify-before-use, test alert, short outbox.
  - Security: password change, authenticator app, passkeys, active sessions, sign out everywhere.
  - Privacy: download my data, erase my account (DPDP).
  - Admin: separate route `/admin`, not rendered for normal users.
- All text in en/hi/kn, keyboard and screen-reader friendly.

## Backend changes that go with it (need approval, several are in protected modules)
1. Separate "senior" from role: new `profile` field, role stays permissions only. (db.py, security.py)
2. Email and phone verification with a one-time code before alerts are sent. (db.py, server.py, notifications.py)
3. Password reset by verified email. (db.py, server.py)
4. Active sessions list and "sign out everywhere". (db.py, server.py)
5. Data export ("download my data") for DPDP. (server.py)
6. Move admin APIs behind a dedicated route and role check. (server.py)
7. Shared-store rate limiting for auth routes (see S-1).

## Order of work
1. Front end only, no backend change: new layout, tabs, signed-out card, translations. Existing APIs unchanged.
2. Backend items 1, 2, 4, 5 with tests, each as its own commit.
3. Admin split and password reset.

## Decisions (21 Dec 2026)
- Backend changes in protected modules (db.py, security.py) approved, each explained first, tested, and committed separately.
- Admins are onboarded by per-person single-use invites (SuperAdmin creates, 48h expiry, recorded). The shared code remains only for the first SuperAdmin.
- API key: keep BYOK Gemini key only (never stored); move it under Security.
- Governance: hide per-user rupee totals on the SuperAdmin dashboard, add an audit log for admin actions, and require SuperAdmin or MFA to publish live rates.

## Stage 1 (done, front end only)
Tabbed signed-in view (Alerts, Security, Privacy, Admin), sign-in first with a switch to create-account, registration trimmed to username, display name and password (alerts and profile are optional), erasure moved to Privacy, en/hi/kn for all static labels, per-user rupee totals no longer shown. Existing APIs unchanged.
Note: the old "first-time setup" SuperAdmin button was inert (no SUPERADMIN option exists since the security hotfix) and is replaced by the guest message; first-SuperAdmin bootstrap moves into the invite flow (Stage 2).
