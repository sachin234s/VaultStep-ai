# VaultStep — Complete User Guide

Welcome to **VaultStep**, an India-first Fixed Deposit (FD) and Recurring Deposit (RD) Strategy Planner & Maturity Tracker. This guide walks you step by step through every screen so anyone—from a first-time saver to a retiree or family planner—can plan, track, and optimize bank deposits confidently.

---

## Table of Contents
1. [Quick Start in 60 Seconds](#1-quick-start-in-60-seconds)
2. [Switching Languages (English, हिन्दी, ಕನ್ನಡ)](#2-switching-languages-english-हिन्दी-ಕನ್ನಡ)
3. [Mode A: Planning a Lump-Sum Investment](#3-mode-a-planning-a-lump-sum-investment)
4. [Mode B: Monthly Savings, Salary Increments & Life Goals](#4-mode-b-monthly-savings-salary-increments--life-goals)
5. [Reading Your Strategy & Expandable Booking Steps](#5-reading-your-strategy--expandable-booking-steps)
6. [Tracking Existing FDs & RDs + Maturity Alerts (`/portfolio`)](#6-tracking-existing-fds--rds--maturity-alerts-portfolio)
7. [Accounts, Family Holders & Roles (`/account`)](#7-accounts-family-holders--roles-account)
8. [Live Bank Rates & Rate-Change Alerts (`/rates`)](#8-live-bank-rates--rate-change-alerts-rates)
9. [Indian Banking & Tax Rules Explained Simply](#9-indian-banking--tax-rules-explained-simply)
10. [Privacy, Security & FAQ](#10-privacy-security--faq)

---

## 1. Quick Start in 60 Seconds

You do **not** need to sign in or share personal documents (no Aadhaar, PAN, or bank login) to use VaultStep:

1. **Open `http://127.0.0.1:8080/`** in your browser.
2. **Fastest option — Click a Starter Card:** Right above the planner you will see 3 one-click starter scenarios:
   - **Earn Monthly Income from ₹10L** (Lump-sum monthly income + emergency ladder)
   - **Save Monthly for Travel & Jewellery** (Monthly budget + 10% annual raise → 1Y Travel + 3Y Jewellery + Surplus Buffer)
   - **Safe PSU Monthly Income (₹15L)** (Senior citizen 60+ PSU-only plan)
3. **Or Type in Plain English:** Inside **"Ask in plain language"**, write a sentence such as:
   - *"I have 10 lakh and need substantial gain in 3 years to buy jewellery and a car"* → automatically configures **Mode A (Grow My Money)** for `₹10,00,000` over `36` months.
   - *"I can save 35000 per month with 10% increment to buy jewellery every 3 years worth 5 lakh and travel every 1 year budget 1.2 lakh"* → automatically configures **Mode B**.
4. **Or Enter Numbers Directly** using either the **Lump-Sum** or **Monthly Savings** tab.

---

## 2. Switching Languages (English, हिन्दी, ಕನ್ನಡ)

In the top-right header bar, click **`English`**, **`हिन्दी`**, or **`ಕನ್ನಡ`**:
- All navigation links, guides, form labels, buttons, strategy walkthroughs, expandable booking steps, and reinvestment plans translate immediately.
- Your chosen language is saved in your browser so every page remembers your preference.

---

## 3. Mode A: Planning a Lump-Sum Investment

Use **Lump-Sum Income & Safety Ladder** when you already have savings (e.g., bonus, maturity proceeds, retirement corpus) to invest at once.

1. **How much do you want to invest? (₹):**
   - Type any amount (minimum ₹5,000) or click quick-pick chips (`₹2L`, `₹5L`, `₹10L`, `₹25L`).
   - A live green badge confirms the exact Indian Lakh/Crore value (e.g., `₹10,00,000 (10.00 Lakhs)`).
2. **What do you want from this money?**
   - **Monthly Income:** Choose this if you want fixed interest credited to your bank account every month. Enter your target monthly payout (or use `₹3k`, `₹5.5k`, `₹10k` chips). VaultStep displays a live realistic pure-interest benchmark (e.g., ~`₹6,000/mo` on `₹10L`). If your target exceeds pure interest, VaultStep warns you upfront and shows how to bridge the gap using staggered maturing FDs.
   - **Grow My Money:** Choose this if you do **not** need monthly cash and want quarterly compounding for maximum maturity wealth (e.g., buying a car or jewellery in 3 years).
3. **For how long? (Duration):**
   - Enter months (`6`–`120`) or tap `1 Yr`, `2 Yrs`, `3 Yrs`, or `5 Yrs`.
4. **Optional Settings (`Optional: Choose Specific Banks, Tax Bracket, Senior Citizen & RBI Outlook ▾`):**
   - **Your Tax Bracket:** `0%` to `30%` so every payout/maturity is shown **after tax**.
   - **Expected Interest Rate Trend (RBI):**
     - *Rate-Cut Expected:* Locks longer tenures (`2Y–5Y`) now before banks lower slab rates.
     - *Neutral / Hold:* Captures peak special tenures (`400D`, `444D`, `18M`).
     - *Rate-Hike Expected:* Keeps deposits shorter (`6M–1Y`) so you re-lock at higher rates later.
   - **Senior Citizen (60+):** Applies `+0.50%` extra bank interest and the `₹1,00,000` TDS threshold.
   - **Allowed Bank Types & Optional Specific Banks:** Leave specific banks unchecked to automatically pick the best rates across allowed tiers (`PSU`, `Private`, `SFB`), or check only your preferred banks (e.g., `SBI` and `HDFC Bank`).

---

## 4. Mode B: Monthly Savings, Salary Increments & Life Goals

Use **Monthly Savings + Increment Goals** when you save out of monthly income and want to fund repeating life milestones without loans or breaking emergency savings.

1. **Monthly Savings Capacity (₹):** Enter what you can save today (or tap `₹15k`–`₹75k`).
2. **Expected Annual Salary / Savings Increment (%):** Enter your typical yearly raise (e.g., `10%`).
3. **Your Recurring Life Goals:**
   - Default examples include **Annual Travel & Holidays** (`₹1,20,000` every `1` year) and **Jewellery Milestone** (`₹5,00,000` every `3` years).
   - Click **+ Add Another Goal** to add up to 8 goals (gadgets, education fees, car service, etc.), or `✕` to remove one.
   - **Inflation Toggle (Recommended):** Automatically adjusts future goal costs (e.g., ~`6.5%` for Travel, ~`8.5%` for Gold/Jewellery) and grosses up your monthly RD for your tax slab so your **net maturity** meets the real future price.
4. **100% Budget Accounting:**
   - If your goal RDs cost less than your monthly savings (e.g., `₹26,500/mo` out of `₹35,000/mo`), VaultStep automatically allocates the remaining `₹8,500/mo` into a **Surplus Wealth & Emergency Buffer RD** so 100% of your budget is purposefully deployed.
   - If goals exceed Year-1 savings, VaultStep flags the shortfall and suggests **Increment Rescue Options** (showing in which future year your annual raise closes the gap, or how extending a goal by 1 year reduces monthly strain).

---

## 5. Reading Your Strategy & Expandable Booking Steps

Every generated strategy has four clear layers:
1. **Plain-English Action Walkthrough (`Step 1`, `Step 2`, ...):** Summarizes in everyday terms what deposits to open, how much goes into each bank, and how it achieves your goal.
2. **KPI Cards:** Highlights your weighted rate, monthly post-tax income / deployed RDs, and projected total value.
3. **Deposit / Goal Cards with Expandable Booking Steps:**
   - Each card shows the bank, tenure, rate, and ₹ amount cleanly.
   - Click **"How to open & execute this step-by-step ▾"** on any card to expand exact NetBanking/App instructions, payout mode (`Monthly Non-Cumulative` vs. `Cumulative`), salary-day auto-debit scheduling, maturity instructions, and Form 15G/15H reminders.
4. **Feedback & Adaptive Learning:** Click `👍 Clear & Helpful`, `Prefer Safer PSU Banks Only`, `Need More Emergency Liquidity`, or `Want Higher Interest Yield` (or enter a custom note) so VaultStep remembers your preference for every future plan in your session.

---

## 6. Tracking Existing FDs & RDs + Maturity Alerts (`/portfolio`)

Never lose interest to silent bank auto-renewals or idle 3% savings accounts:

1. Click **My Deposits & Alerts** in the header (or click **"Load Sample Family Deposits"** to try it immediately with 1-click demo data).
2. **Add Your Existing FDs/RDs:** Enter Account Holder (`Self`, `Spouse`, `Parent (60+)`), Bank, Type (`FD` or `RD`), Principal or Monthly amount, Rate `%`, Start Date, Maturity Date, and whether Bank Auto-Renew is ON.
3. **Automatic Maturity Alerts:**
   - **🔔 Urgent 5-Day Alert (`≤ 5 days` left):** High-priority alert across both `/` and `/portfolio` reminding you to turn off auto-renew before maturity.
   - **📅 1-Month Notice (`6–30 days` left):** Advance notice so you can compare rates ahead of time.
4. **AI Reinvestment Playbook:** For every deposit, VaultStep compares your old interest rate against current slabs under your selected RBI policy outlook, shows how much extra ₹/year you can gain, and provides expandable step-by-step rollover instructions—plus a **per-holder, per-bank DICGC ₹5L check**.
5. **Agentic Wealth Copilot & Equity XLS Bridge (`/` & `/portfolio`):**
   - Ask the **Agentic Wealth Copilot** on `/` about FD break-vs-hold math (*"Should I break my ₹4L FD @ 6.5% to move to 8.2%?"*) or TDS/DICGC audits across your saved portfolio.
   - On `/portfolio`, upload your broker `.xlsx`/`.csv`/`.xls` equity holdings (or click **Load Sample Equity Portfolio**) to view STCG vs LTCG tax-harvesting rooms (`₹1.25L` Section 112A exemption), sector/single-stock concentration alerts, disclosure watchpoints, and safe profit-to-FD sweep options (always paired with an explicit SEBI non-advisory educational warning).

---

## 7. Accounts, Family Holders & Roles (`/account`)

VaultStep works seamlessly in **Guest Mode**, or you can create an optional account on **Account & Roles** (`/account`):

| Role | Who It's For | What It Unlocks |
| :--- | :--- | :--- |
| **`USER`** | Individual & Family Savers | Syncs existing FDs/RDs across sessions; tracks multiple family holders (`Self`, `Spouse`) separately for DICGC ₹5L caps. |
| **`SENIOR`** | Senior Citizens (60+ yrs) | Automatically enables Senior Citizen `+0.50%` rates and `₹1,00,000` Section 194A TDS thresholds in the planner. |
| **`ADMIN`** | Bank Rate Managers | Unlocks **Official Rate Publishing** on `/rates` and the **Admin User & Role Management Console** on `/account` (change user roles, remove accounts, view the secondary-admin invite code, purge dormant guest sessions). Requires an invite code once an Admin exists. |
| **`SUPERADMIN`** | First-User Owner / Lead Admin | Created by the **very first administrator** with **no invite code required** (bootstrap mode), or promoted by an existing `SUPERADMIN`. Unlocks the **SuperAdmin Platform & User Activity Dashboard** (per-user deposits, plans generated, alerts, feedback, and recent platform activity) in addition to all `ADMIN` powers. |

> **First-Time Setup, Persistent Login & Multi-Channel Alerts:**
> - **First Admin Setup:** If no administrator exists yet, open `/account` and click **Setup First SuperAdmin** (no invite code needed).
> - **Email / WhatsApp / SMS Maturity & Rate Alerts:** During registration (or anytime in **Maturity & Rate Alert Channels** on `/account`), optionally enter your **Email** and/or **10-digit Mobile / WhatsApp Number** (`+91`). VaultStep automatically dispatches 5-day urgent / 1-month FD & RD maturity reminders and triggered bank rate alerts across your chosen channel (`EMAIL`, `WHATSAPP`, `SMS`, or `ALL`) and logs every delivery inside your **Notification Outbox** (with a **Send Test Alert** button).
> - **Persistent Top-Right Bar & Saved State:** Once signed in, your name, `@username`, role badge, and a **Sign Out** button stay visible at the **top right of every tab**. All your generated plans, feedback preferences, rate alerts, and deposits automatically save under your user account (`user:<id>`) and restore whenever you sign back in.
> - **Guest Migration:** Deposits, plans, and alerts created in Guest Mode during the same session automatically merge into your account when you register or sign in.

---

## 8. Live Bank Rates & Rate-Change Alerts (`/rates`)

- Filter FD and RD rates (Regular & Senior Citizen) across **12 Indian banks**: **PSU** (`SBI`, `Bank of Baroda`, `PNB`, `Canara Bank`), **Private** (`HDFC Bank`, `ICICI Bank`, `Axis Bank`, `Kotak Mahindra Bank`), and **Small Finance Banks** (`Ujjivan SFB`, `Equitas SFB`, `Jana SFB`, `Suryoday SFB`), including special high-yield tenures (`390 Days`, `400 Days`, `444 Days`, `15 Months`, `18 Months`, `2 Years Special`).
- Create **Rate-Change Alerts** on the bottom-right panel of `/` (e.g., *"Notify me if SBI FD rate rises ≥ 7.50%"*).
- Use the **Simulate Rate Move (`+25 bps` / `-25 bps`)** tool on `/rates` to test how rate alerts trigger immediately across the app.

---

## 9. Indian Banking & Tax Rules Explained Simply

- **Quarterly Compounding:** Scheduled Indian banks compound FD and RD interest quarterly (`4` times/year). Monthly-payout FDs pay a slightly discounted monthly rate equivalent to quarterly compounding.
- **DICGC ₹5,00,000 Insurance Cap:** Every depositor is insured up to ₹5,00,000 (principal + accrued interest combined) **per bank**. Splitting across banks—or across family member PANs—maximizes insured coverage.
- **Section 194A TDS:** Banks deduct `10%` TDS (with PAN; `20%` without PAN) if your aggregate annual interest at a bank exceeds **`₹50,000`** (or **`₹1,00,000`** for Senior Citizens 60+). If your total taxable income is below the tax threshold, submit **Form 15G / 15H** to your bank to avoid TDS deduction.
- **Split-RD Trick:** Splitting a large monthly RD (e.g., `₹16,200/mo`) into two smaller RDs (`₹9,700 + ₹6,500`) lets you break only one deposit during an emergency while the second continues earning full interest.

---

## 10. Privacy, Security & FAQ

- **What personal data does VaultStep store?** Only your session plans, feedback preferences, rate alerts, optional portfolio entries, optional username/PBKDF2 password hash (`310k` iterations), and optional Email / `+91` WhatsApp or SMS contact chosen exclusively for alerts. Aadhaar, PAN, and bank login credentials are never requested and are actively blocked if entered in free-text fields.
- **How do I erase my data or delete my account?** Guest users can click **Reset Session Data** on `/`. Signed-in users can permanently delete their account, deposits, notification history, and preferences under **Right to Erasure (India DPDP Act, 2023)** at the bottom of `/account` after confirming their password.
- **Is VaultStep a SEBI Investment Adviser?** No. VaultStep is an educational calculation simulator and rate tracker. Always confirm live bank slab rates and premature-withdrawal rules with your bank before booking.
