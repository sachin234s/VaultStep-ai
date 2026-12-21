# VaultStep change-request checklist

Run every step before a change request or PR is called ready. Record each as PASS, FAIL or NOT CHECKED, with evidence.
Never merge, push to `main`, or test on production without the owner's explicit go-ahead. Test on staging.

1. **Security first.** Review the API, UI and server together: auth and roles, input validation, CSP (`style-src 'self'`, no inline styles), cookies and sessions, rate limiting, secrets, error leakage, personal data in logs, CSRF, dependencies. Protected modules (`app/math_engine.py`, `app/portfolio.py`, `app/rates_policy.py`, `app/security.py`, `app/db.py`) and API contracts change only with the owner's approval. Tests never read Turso credentials.
2. **Stay on requirement, update docs.** The product promise is: tell us a goal and amount, get a multi-bank FD/RD strategy. Flag anything that diverges. Update the README and docs for each changed behaviour, route or setting.
3. **Three languages.** Check English, Hindi and Kannada on every changed page at 1440px and 390px: key parity, no stray English except proper nouns and user input, no overflow, no console errors. Hindi and Kannada text needs native-speaker review.
4. **Security specialist pass (Indian standards).** DPDP Act 2023 (consent, minimisation, erasure, grievance contact), CERT-In 2022 directions (incident reporting in 6 hours, 180-day logs), RBI/DICGC wording accuracy, SEBI disclaimers on equity content, OWASP ASVS and Top 10, data location for Turso and Vercel. List findings by severity, each with a fix.
5. **Plain-language smart answers.** Use AI to explain engine results in simple words, grounded in the deterministic numbers. Never label rule-based logic as AI. Send no personal identifiers to a model. Keep the educational, not-advice disclaimer.
6. **Shrewd-user UX review.** Review as a first-time user, laptop first then phone: first-screen clarity, actions per screen, empty/loading/error states, keyboard use, contrast, dark mode, touch targets. Give prioritised feedback and fix the high-priority items.

Finish with the full test suite, a staging test, and a short report with screenshots.
