# feat/ui-redesign → main: UI redesign, Google-only sign-in with approval, RBAC/UBAC, DPDP

## What this changes
**UI (laptop-first, also phone; English, Hindi, Kannada)**
- New planner wizard, goal builder, voice input and plain-language results.
- Redesigned My Deposits, My Equity, Bank Rates (tenure matrix) and Account pages.
- Public rate preview is a dry run. Publishing official rates is a separate SuperAdmin action.

**Sign-in and accounts**
- Google sign-in only (OIDC with PKCE, state bound to the browser session, nonce). Password, MFA, passkey, invite and admin-code flows are removed; their routes return 404.
- New users accept the consent notice, give basic details, then wait for SuperAdmin approval (approval can be switched off). Approval and decision emails go out by SMTP.
- Roles are USER and SUPERADMIN. The owner email (`VAULTSTEP_SUPERADMIN_EMAIL`) always keeps SuperAdmin.
- SuperAdmin: approvals queue, suspend/reinstate, two-step delete, purge guests, audit log.
- Old password accounts are retired on first deploy (data kept until purged). Everyone signs in fresh with Google.

**Security**
- Publishing rates needs SuperAdmin plus a fresh Google re-login in the last 10 minutes.
- Server Gemini key is used only for SuperAdmin; users bring their own key; guests get the local engine.
- Session key is stable across serverless instances; the idle timeout (15 min) counts any request as activity.
- Each person's data (deposits, plans, alerts, equity, feedback, notifications) is tested to stay with its owner.

**Privacy (DPDP Act 2023, DPDP Rules 2025)**
- New privacy notice in three languages: what is kept, why, processors, retention, rights, 90-day grievance reply.
- Consent asks for 18+ and links to the notice. Members can download all their data (JSON) and erase their account by typing their email.

## Before merging: production (`vault-step-ai`) settings
- [x] Production-only variables: Turso URL/token, session secret, contact email and address.
- [x] Google client ID/secret (production OAuth client), `VAULTSTEP_PUBLIC_URL`, `VAULTSTEP_SUPERADMIN_EMAIL`, SMTP variables.
- [x] Preview builds stopped in the production project.
- [ ] Google Cloud: authorised redirect URI `https://vaultstep-ai.vercel.app/auth/google/callback`.

## After merging
1. Sign in with Google as the owner, accept consent: you land as SuperAdmin.
2. Publish a test rate change: you are asked to confirm with Google first.
3. Sign up a second account in another browser: approval email arrives; approve it.
4. Account, Privacy: download your data.
5. Delete `VAULTSTEP_ADMIN_CODE` from production and redeploy.

## Rollback
Redeploy the previous production deployment in Vercel. Database changes are additive (new columns/tables), so the old code still runs; retired password accounts would stay retired.

## Tests
138 automated tests pass locally. Browser checks in English, Hindi and Kannada at 1440/1280 and 390 px. Staging (`vault-step-ph2`) verified by the owner for sign-in, approvals, delete and sessions.
