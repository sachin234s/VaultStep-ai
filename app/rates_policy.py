"""Indian bank FD/RD rate snapshots, RBI monetary policy context, and rate-alert triggers."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from app.config import DB_PATH, DICGC_INSURANCE_CAP_INR, TDS_THRESHOLD_REGULAR_INR, TDS_THRESHOLD_SENIOR_INR, TURSO_URL
from app.db import _execute_batch, get_connection, is_turso_active, utc_now_iso

_SEEDED_TARGETS: set[tuple[str, bool, str]] = set()
_RATES_CACHE: dict[tuple[str, bool, str], tuple[float, list[dict[str, Any]]]] = {}
_RATES_CACHE_TTL_SEC = 60.0

SUPPORTED_BANKS: tuple[dict[str, str], ...] = (
    {"bank_id": "sbi", "bank_name": "State Bank of India (SBI)", "short_name": "SBI", "tier": "PSU"},
    {"bank_id": "bob", "bank_name": "Bank of Baroda", "short_name": "Bank of Baroda", "tier": "PSU"},
    {"bank_id": "pnb", "bank_name": "Punjab National Bank (PNB)", "short_name": "PNB", "tier": "PSU"},
    {"bank_id": "canara", "bank_name": "Canara Bank", "short_name": "Canara Bank", "tier": "PSU"},
    {"bank_id": "hdfc", "bank_name": "HDFC Bank", "short_name": "HDFC Bank", "tier": "PRIVATE"},
    {"bank_id": "icici", "bank_name": "ICICI Bank", "short_name": "ICICI Bank", "tier": "PRIVATE"},
    {"bank_id": "axis", "bank_name": "Axis Bank", "short_name": "Axis Bank", "tier": "PRIVATE"},
    {"bank_id": "kotak", "bank_name": "Kotak Mahindra Bank", "short_name": "Kotak Bank", "tier": "PRIVATE"},
    {"bank_id": "ujjivan", "bank_name": "Ujjivan Small Finance Bank", "short_name": "Ujjivan SFB", "tier": "SFB"},
    {"bank_id": "equitas", "bank_name": "Equitas Small Finance Bank", "short_name": "Equitas SFB", "tier": "SFB"},
    {"bank_id": "jana", "bank_name": "Jana Small Finance Bank", "short_name": "Jana SFB", "tier": "SFB"},
    {"bank_id": "suryoday", "bank_name": "Suryoday Small Finance Bank", "short_name": "Suryoday SFB", "tier": "SFB"},
)

SEED_RATES: list[dict[str, Any]] = [
    # PSU Banks
    {"bank_id": "sbi", "bank_name": "State Bank of India (SBI)", "tier": "PSU", "tenure_label": "6 Months", "tenure_months": 6, "fd_rate": 5.75, "senior_fd_rate": 6.25, "rd_rate": 5.75, "senior_rd_rate": 6.25, "is_special": 0},
    {"bank_id": "sbi", "bank_name": "State Bank of India (SBI)", "tier": "PSU", "tenure_label": "1 Year", "tenure_months": 12, "fd_rate": 6.80, "senior_fd_rate": 7.30, "rd_rate": 6.50, "senior_rd_rate": 7.00, "is_special": 0},
    {"bank_id": "sbi", "bank_name": "State Bank of India (SBI)", "tier": "PSU", "tenure_label": "444 Days (Amrit Vrishti)", "tenure_months": 15, "fd_rate": 7.25, "senior_fd_rate": 7.75, "rd_rate": 6.80, "senior_rd_rate": 7.30, "is_special": 1},
    {"bank_id": "sbi", "bank_name": "State Bank of India (SBI)", "tier": "PSU", "tenure_label": "2 Years", "tenure_months": 24, "fd_rate": 7.00, "senior_fd_rate": 7.50, "rd_rate": 6.75, "senior_rd_rate": 7.25, "is_special": 0},
    {"bank_id": "sbi", "bank_name": "State Bank of India (SBI)", "tier": "PSU", "tenure_label": "3 Years", "tenure_months": 36, "fd_rate": 6.75, "senior_fd_rate": 7.25, "rd_rate": 6.75, "senior_rd_rate": 7.25, "is_special": 0},
    {"bank_id": "sbi", "bank_name": "State Bank of India (SBI)", "tier": "PSU", "tenure_label": "5 Years", "tenure_months": 60, "fd_rate": 6.50, "senior_fd_rate": 7.50, "rd_rate": 6.50, "senior_rd_rate": 7.25, "is_special": 0},

    {"bank_id": "bob", "bank_name": "Bank of Baroda", "tier": "PSU", "tenure_label": "6 Months", "tenure_months": 6, "fd_rate": 5.60, "senior_fd_rate": 6.10, "rd_rate": 5.60, "senior_rd_rate": 6.10, "is_special": 0},
    {"bank_id": "bob", "bank_name": "Bank of Baroda", "tier": "PSU", "tenure_label": "1 Year", "tenure_months": 12, "fd_rate": 6.85, "senior_fd_rate": 7.35, "rd_rate": 6.60, "senior_rd_rate": 7.10, "is_special": 0},
    {"bank_id": "bob", "bank_name": "Bank of Baroda", "tier": "PSU", "tenure_label": "400 Days (Utsav)", "tenure_months": 13, "fd_rate": 7.30, "senior_fd_rate": 7.80, "rd_rate": 6.75, "senior_rd_rate": 7.25, "is_special": 1},
    {"bank_id": "bob", "bank_name": "Bank of Baroda", "tier": "PSU", "tenure_label": "2 Years", "tenure_months": 24, "fd_rate": 7.00, "senior_fd_rate": 7.50, "rd_rate": 6.80, "senior_rd_rate": 7.30, "is_special": 0},
    {"bank_id": "bob", "bank_name": "Bank of Baroda", "tier": "PSU", "tenure_label": "3 Years", "tenure_months": 36, "fd_rate": 7.15, "senior_fd_rate": 7.65, "rd_rate": 6.90, "senior_rd_rate": 7.40, "is_special": 0},
    {"bank_id": "bob", "bank_name": "Bank of Baroda", "tier": "PSU", "tenure_label": "5 Years", "tenure_months": 60, "fd_rate": 6.80, "senior_fd_rate": 7.40, "rd_rate": 6.65, "senior_rd_rate": 7.15, "is_special": 0},

    {"bank_id": "pnb", "bank_name": "Punjab National Bank (PNB)", "tier": "PSU", "tenure_label": "6 Months", "tenure_months": 6, "fd_rate": 5.50, "senior_fd_rate": 6.00, "rd_rate": 5.50, "senior_rd_rate": 6.00, "is_special": 0},
    {"bank_id": "pnb", "bank_name": "Punjab National Bank (PNB)", "tier": "PSU", "tenure_label": "1 Year", "tenure_months": 12, "fd_rate": 6.80, "senior_fd_rate": 7.30, "rd_rate": 6.60, "senior_rd_rate": 7.10, "is_special": 0},
    {"bank_id": "pnb", "bank_name": "Punjab National Bank (PNB)", "tier": "PSU", "tenure_label": "400 Days Special", "tenure_months": 13, "fd_rate": 7.25, "senior_fd_rate": 7.75, "rd_rate": 6.80, "senior_rd_rate": 7.30, "is_special": 1},
    {"bank_id": "pnb", "bank_name": "Punjab National Bank (PNB)", "tier": "PSU", "tenure_label": "2 Years", "tenure_months": 24, "fd_rate": 6.80, "senior_fd_rate": 7.30, "rd_rate": 6.70, "senior_rd_rate": 7.20, "is_special": 0},
    {"bank_id": "pnb", "bank_name": "Punjab National Bank (PNB)", "tier": "PSU", "tenure_label": "3 Years", "tenure_months": 36, "fd_rate": 7.00, "senior_fd_rate": 7.50, "rd_rate": 6.85, "senior_rd_rate": 7.35, "is_special": 0},
    {"bank_id": "pnb", "bank_name": "Punjab National Bank (PNB)", "tier": "PSU", "tenure_label": "5 Years", "tenure_months": 60, "fd_rate": 6.55, "senior_fd_rate": 7.05, "rd_rate": 6.55, "senior_rd_rate": 7.05, "is_special": 0},

    {"bank_id": "canara", "bank_name": "Canara Bank", "tier": "PSU", "tenure_label": "6 Months", "tenure_months": 6, "fd_rate": 5.75, "senior_fd_rate": 6.25, "rd_rate": 5.75, "senior_rd_rate": 6.25, "is_special": 0},
    {"bank_id": "canara", "bank_name": "Canara Bank", "tier": "PSU", "tenure_label": "1 Year", "tenure_months": 12, "fd_rate": 6.85, "senior_fd_rate": 7.35, "rd_rate": 6.65, "senior_rd_rate": 7.15, "is_special": 0},
    {"bank_id": "canara", "bank_name": "Canara Bank", "tier": "PSU", "tenure_label": "444 Days Special", "tenure_months": 15, "fd_rate": 7.25, "senior_fd_rate": 7.75, "rd_rate": 6.90, "senior_rd_rate": 7.40, "is_special": 1},
    {"bank_id": "canara", "bank_name": "Canara Bank", "tier": "PSU", "tenure_label": "2 Years", "tenure_months": 24, "fd_rate": 7.00, "senior_fd_rate": 7.50, "rd_rate": 6.85, "senior_rd_rate": 7.35, "is_special": 0},
    {"bank_id": "canara", "bank_name": "Canara Bank", "tier": "PSU", "tenure_label": "3 Years", "tenure_months": 36, "fd_rate": 6.85, "senior_fd_rate": 7.35, "rd_rate": 6.80, "senior_rd_rate": 7.30, "is_special": 0},
    {"bank_id": "canara", "bank_name": "Canara Bank", "tier": "PSU", "tenure_label": "5 Years", "tenure_months": 60, "fd_rate": 6.70, "senior_fd_rate": 7.20, "rd_rate": 6.65, "senior_rd_rate": 7.15, "is_special": 0},

    # Large Private Banks
    {"bank_id": "hdfc", "bank_name": "HDFC Bank", "tier": "PRIVATE", "tenure_label": "6 Months", "tenure_months": 6, "fd_rate": 5.75, "senior_fd_rate": 6.25, "rd_rate": 5.75, "senior_rd_rate": 6.25, "is_special": 0},
    {"bank_id": "hdfc", "bank_name": "HDFC Bank", "tier": "PRIVATE", "tenure_label": "1 Year", "tenure_months": 12, "fd_rate": 6.60, "senior_fd_rate": 7.10, "rd_rate": 6.60, "senior_rd_rate": 7.10, "is_special": 0},
    {"bank_id": "hdfc", "bank_name": "HDFC Bank", "tier": "PRIVATE", "tenure_label": "18 Months Special", "tenure_months": 18, "fd_rate": 7.25, "senior_fd_rate": 7.75, "rd_rate": 7.00, "senior_rd_rate": 7.50, "is_special": 1},
    {"bank_id": "hdfc", "bank_name": "HDFC Bank", "tier": "PRIVATE", "tenure_label": "2 Years", "tenure_months": 24, "fd_rate": 7.00, "senior_fd_rate": 7.50, "rd_rate": 7.00, "senior_rd_rate": 7.50, "is_special": 0},
    {"bank_id": "hdfc", "bank_name": "HDFC Bank", "tier": "PRIVATE", "tenure_label": "3 Years", "tenure_months": 36, "fd_rate": 7.00, "senior_fd_rate": 7.50, "rd_rate": 7.00, "senior_rd_rate": 7.50, "is_special": 0},
    {"bank_id": "hdfc", "bank_name": "HDFC Bank", "tier": "PRIVATE", "tenure_label": "5 Years", "tenure_months": 60, "fd_rate": 7.00, "senior_fd_rate": 7.50, "rd_rate": 7.00, "senior_rd_rate": 7.50, "is_special": 0},

    {"bank_id": "icici", "bank_name": "ICICI Bank", "tier": "PRIVATE", "tenure_label": "6 Months", "tenure_months": 6, "fd_rate": 5.80, "senior_fd_rate": 6.30, "rd_rate": 5.80, "senior_rd_rate": 6.30, "is_special": 0},
    {"bank_id": "icici", "bank_name": "ICICI Bank", "tier": "PRIVATE", "tenure_label": "1 Year", "tenure_months": 12, "fd_rate": 6.70, "senior_fd_rate": 7.20, "rd_rate": 6.70, "senior_rd_rate": 7.20, "is_special": 0},
    {"bank_id": "icici", "bank_name": "ICICI Bank", "tier": "PRIVATE", "tenure_label": "18 Months Special", "tenure_months": 18, "fd_rate": 7.25, "senior_fd_rate": 7.80, "rd_rate": 7.05, "senior_rd_rate": 7.55, "is_special": 1},
    {"bank_id": "icici", "bank_name": "ICICI Bank", "tier": "PRIVATE", "tenure_label": "2 Years", "tenure_months": 24, "fd_rate": 7.05, "senior_fd_rate": 7.55, "rd_rate": 7.05, "senior_rd_rate": 7.55, "is_special": 0},
    {"bank_id": "icici", "bank_name": "ICICI Bank", "tier": "PRIVATE", "tenure_label": "3 Years", "tenure_months": 36, "fd_rate": 7.00, "senior_fd_rate": 7.50, "rd_rate": 7.00, "senior_rd_rate": 7.50, "is_special": 0},
    {"bank_id": "icici", "bank_name": "ICICI Bank", "tier": "PRIVATE", "tenure_label": "5 Years", "tenure_months": 60, "fd_rate": 7.00, "senior_fd_rate": 7.50, "rd_rate": 6.90, "senior_rd_rate": 7.40, "is_special": 0},

    {"bank_id": "axis", "bank_name": "Axis Bank", "tier": "PRIVATE", "tenure_label": "6 Months", "tenure_months": 6, "fd_rate": 5.75, "senior_fd_rate": 6.25, "rd_rate": 5.75, "senior_rd_rate": 6.25, "is_special": 0},
    {"bank_id": "axis", "bank_name": "Axis Bank", "tier": "PRIVATE", "tenure_label": "1 Year", "tenure_months": 12, "fd_rate": 6.70, "senior_fd_rate": 7.20, "rd_rate": 6.70, "senior_rd_rate": 7.20, "is_special": 0},
    {"bank_id": "axis", "bank_name": "Axis Bank", "tier": "PRIVATE", "tenure_label": "15 Months Special", "tenure_months": 15, "fd_rate": 7.25, "senior_fd_rate": 7.75, "rd_rate": 7.05, "senior_rd_rate": 7.55, "is_special": 1},
    {"bank_id": "axis", "bank_name": "Axis Bank", "tier": "PRIVATE", "tenure_label": "2 Years", "tenure_months": 24, "fd_rate": 7.10, "senior_fd_rate": 7.60, "rd_rate": 7.00, "senior_rd_rate": 7.50, "is_special": 0},
    {"bank_id": "axis", "bank_name": "Axis Bank", "tier": "PRIVATE", "tenure_label": "3 Years", "tenure_months": 36, "fd_rate": 7.10, "senior_fd_rate": 7.60, "rd_rate": 7.00, "senior_rd_rate": 7.50, "is_special": 0},
    {"bank_id": "axis", "bank_name": "Axis Bank", "tier": "PRIVATE", "tenure_label": "5 Years", "tenure_months": 60, "fd_rate": 7.00, "senior_fd_rate": 7.50, "rd_rate": 6.95, "senior_rd_rate": 7.45, "is_special": 0},

    {"bank_id": "kotak", "bank_name": "Kotak Mahindra Bank", "tier": "PRIVATE", "tenure_label": "6 Months", "tenure_months": 6, "fd_rate": 6.00, "senior_fd_rate": 6.50, "rd_rate": 6.00, "senior_rd_rate": 6.50, "is_special": 0},
    {"bank_id": "kotak", "bank_name": "Kotak Mahindra Bank", "tier": "PRIVATE", "tenure_label": "1 Year", "tenure_months": 12, "fd_rate": 7.10, "senior_fd_rate": 7.60, "rd_rate": 6.90, "senior_rd_rate": 7.40, "is_special": 0},
    {"bank_id": "kotak", "bank_name": "Kotak Mahindra Bank", "tier": "PRIVATE", "tenure_label": "390 Days Special", "tenure_months": 13, "fd_rate": 7.40, "senior_fd_rate": 7.90, "rd_rate": 7.05, "senior_rd_rate": 7.55, "is_special": 1},
    {"bank_id": "kotak", "bank_name": "Kotak Mahindra Bank", "tier": "PRIVATE", "tenure_label": "2 Years", "tenure_months": 24, "fd_rate": 7.15, "senior_fd_rate": 7.65, "rd_rate": 7.00, "senior_rd_rate": 7.50, "is_special": 0},
    {"bank_id": "kotak", "bank_name": "Kotak Mahindra Bank", "tier": "PRIVATE", "tenure_label": "3 Years", "tenure_months": 36, "fd_rate": 7.00, "senior_fd_rate": 7.50, "rd_rate": 6.95, "senior_rd_rate": 7.45, "is_special": 0},
    {"bank_id": "kotak", "bank_name": "Kotak Mahindra Bank", "tier": "PRIVATE", "tenure_label": "5 Years", "tenure_months": 60, "fd_rate": 6.60, "senior_fd_rate": 7.10, "rd_rate": 6.60, "senior_rd_rate": 7.10, "is_special": 0},

    # Small Finance Banks (DICGC-insured up to ₹5L per bank)
    {"bank_id": "ujjivan", "bank_name": "Ujjivan Small Finance Bank", "tier": "SFB", "tenure_label": "6 Months", "tenure_months": 6, "fd_rate": 6.50, "senior_fd_rate": 7.00, "rd_rate": 6.50, "senior_rd_rate": 7.00, "is_special": 0},
    {"bank_id": "ujjivan", "bank_name": "Ujjivan Small Finance Bank", "tier": "SFB", "tenure_label": "1 Year", "tenure_months": 12, "fd_rate": 8.00, "senior_fd_rate": 8.50, "rd_rate": 7.75, "senior_rd_rate": 8.25, "is_special": 0},
    {"bank_id": "ujjivan", "bank_name": "Ujjivan Small Finance Bank", "tier": "SFB", "tenure_label": "15 Months Special", "tenure_months": 15, "fd_rate": 8.25, "senior_fd_rate": 8.75, "rd_rate": 8.00, "senior_rd_rate": 8.50, "is_special": 1},
    {"bank_id": "ujjivan", "bank_name": "Ujjivan Small Finance Bank", "tier": "SFB", "tenure_label": "2 Years", "tenure_months": 24, "fd_rate": 7.75, "senior_fd_rate": 8.25, "rd_rate": 7.60, "senior_rd_rate": 8.10, "is_special": 0},
    {"bank_id": "ujjivan", "bank_name": "Ujjivan Small Finance Bank", "tier": "SFB", "tenure_label": "3 Years", "tenure_months": 36, "fd_rate": 7.50, "senior_fd_rate": 8.00, "rd_rate": 7.40, "senior_rd_rate": 7.90, "is_special": 0},
    {"bank_id": "ujjivan", "bank_name": "Ujjivan Small Finance Bank", "tier": "SFB", "tenure_label": "5 Years", "tenure_months": 60, "fd_rate": 7.20, "senior_fd_rate": 7.70, "rd_rate": 7.10, "senior_rd_rate": 7.60, "is_special": 0},

    {"bank_id": "equitas", "bank_name": "Equitas Small Finance Bank", "tier": "SFB", "tenure_label": "6 Months", "tenure_months": 6, "fd_rate": 6.40, "senior_fd_rate": 6.90, "rd_rate": 6.40, "senior_rd_rate": 6.90, "is_special": 0},
    {"bank_id": "equitas", "bank_name": "Equitas Small Finance Bank", "tier": "SFB", "tenure_label": "1 Year", "tenure_months": 12, "fd_rate": 7.90, "senior_fd_rate": 8.40, "rd_rate": 7.65, "senior_rd_rate": 8.15, "is_special": 0},
    {"bank_id": "equitas", "bank_name": "Equitas Small Finance Bank", "tier": "SFB", "tenure_label": "444 Days Special", "tenure_months": 15, "fd_rate": 8.20, "senior_fd_rate": 8.70, "rd_rate": 7.90, "senior_rd_rate": 8.40, "is_special": 1},
    {"bank_id": "equitas", "bank_name": "Equitas Small Finance Bank", "tier": "SFB", "tenure_label": "2 Years", "tenure_months": 24, "fd_rate": 7.80, "senior_fd_rate": 8.30, "rd_rate": 7.55, "senior_rd_rate": 8.05, "is_special": 0},
    {"bank_id": "equitas", "bank_name": "Equitas Small Finance Bank", "tier": "SFB", "tenure_label": "3 Years", "tenure_months": 36, "fd_rate": 7.60, "senior_fd_rate": 8.10, "rd_rate": 7.40, "senior_rd_rate": 7.90, "is_special": 0},
    {"bank_id": "equitas", "bank_name": "Equitas Small Finance Bank", "tier": "SFB", "tenure_label": "5 Years", "tenure_months": 60, "fd_rate": 7.25, "senior_fd_rate": 7.75, "rd_rate": 7.10, "senior_rd_rate": 7.60, "is_special": 0},

    {"bank_id": "jana", "bank_name": "Jana Small Finance Bank", "tier": "SFB", "tenure_label": "6 Months", "tenure_months": 6, "fd_rate": 6.50, "senior_fd_rate": 7.00, "rd_rate": 6.50, "senior_rd_rate": 7.00, "is_special": 0},
    {"bank_id": "jana", "bank_name": "Jana Small Finance Bank", "tier": "SFB", "tenure_label": "1 Year", "tenure_months": 12, "fd_rate": 8.00, "senior_fd_rate": 8.50, "rd_rate": 7.75, "senior_rd_rate": 8.25, "is_special": 0},
    {"bank_id": "jana", "bank_name": "Jana Small Finance Bank", "tier": "SFB", "tenure_label": "15 Months Special", "tenure_months": 15, "fd_rate": 8.25, "senior_fd_rate": 8.75, "rd_rate": 7.95, "senior_rd_rate": 8.45, "is_special": 1},
    {"bank_id": "jana", "bank_name": "Jana Small Finance Bank", "tier": "SFB", "tenure_label": "2 Years", "tenure_months": 24, "fd_rate": 7.90, "senior_fd_rate": 8.40, "rd_rate": 7.70, "senior_rd_rate": 8.20, "is_special": 0},
    {"bank_id": "jana", "bank_name": "Jana Small Finance Bank", "tier": "SFB", "tenure_label": "3 Years", "tenure_months": 36, "fd_rate": 7.65, "senior_fd_rate": 8.15, "rd_rate": 7.50, "senior_rd_rate": 8.00, "is_special": 0},
    {"bank_id": "jana", "bank_name": "Jana Small Finance Bank", "tier": "SFB", "tenure_label": "5 Years", "tenure_months": 60, "fd_rate": 7.25, "senior_fd_rate": 7.75, "rd_rate": 7.15, "senior_rd_rate": 7.65, "is_special": 0},

    {"bank_id": "suryoday", "bank_name": "Suryoday Small Finance Bank", "tier": "SFB", "tenure_label": "6 Months", "tenure_months": 6, "fd_rate": 6.50, "senior_fd_rate": 7.00, "rd_rate": 6.50, "senior_rd_rate": 7.00, "is_special": 0},
    {"bank_id": "suryoday", "bank_name": "Suryoday Small Finance Bank", "tier": "SFB", "tenure_label": "1 Year", "tenure_months": 12, "fd_rate": 7.95, "senior_fd_rate": 8.45, "rd_rate": 7.75, "senior_rd_rate": 8.25, "is_special": 0},
    {"bank_id": "suryoday", "bank_name": "Suryoday Small Finance Bank", "tier": "SFB", "tenure_label": "15 Months Special", "tenure_months": 15, "fd_rate": 8.15, "senior_fd_rate": 8.65, "rd_rate": 7.90, "senior_rd_rate": 8.40, "is_special": 1},
    {"bank_id": "suryoday", "bank_name": "Suryoday Small Finance Bank", "tier": "SFB", "tenure_label": "2 Years Special", "tenure_months": 24, "fd_rate": 8.25, "senior_fd_rate": 8.75, "rd_rate": 8.00, "senior_rd_rate": 8.50, "is_special": 1},
    {"bank_id": "suryoday", "bank_name": "Suryoday Small Finance Bank", "tier": "SFB", "tenure_label": "3 Years", "tenure_months": 36, "fd_rate": 7.80, "senior_fd_rate": 8.30, "rd_rate": 7.60, "senior_rd_rate": 8.10, "is_special": 0},
    {"bank_id": "suryoday", "bank_name": "Suryoday Small Finance Bank", "tier": "SFB", "tenure_label": "5 Years", "tenure_months": 60, "fd_rate": 7.40, "senior_fd_rate": 7.90, "rd_rate": 7.25, "senior_rd_rate": 7.75, "is_special": 0},
]

POLICY_PROFILES: dict[str, dict[str, str]] = {
    "RATE_CUT_EXPECTED": {
        "label": "RBI Rate-Cut Cycle Expected",
        "rbi_repo_context": "When RBI MPC signals easing, commercial banks typically trim peak 15M–5Y FD/RD slabs within 2–6 weeks.",
        "strategy_bias": "Lock in 2Y–5Y core FDs & multi-year goal RDs now to protect higher yields before slab cuts.",
    },
    "HOLD_NEUTRAL": {
        "label": "RBI Neutral / Hold Stance",
        "rbi_repo_context": "Rates are range-bound; banks compete selectively via special tenures (400D/444D/18M).",
        "strategy_bias": "Capture peak special-tenure FD rates (13M–18M) paired with rolling 1Y/2Y ladders.",
    },
    "RATE_HIKE_EXPECTED": {
        "label": "RBI Rate-Hike / Tight Liquidity",
        "rbi_repo_context": "Tight liquidity or inflation risk pushes banks to raise short-to-medium deposit rates.",
        "strategy_bias": "Stay liquid in 6M–1Y ladders so maturing deposits re-price upward at higher future rates.",
    },
}


def seed_rates_if_empty(db_path: Path = DB_PATH) -> None:
    use_turso = is_turso_active(db_path)
    turso_url = (os.environ.get("VAULTSTEP_TURSO_URL", "").strip() or TURSO_URL) if use_turso else ""
    cache_key = (str(db_path), use_turso, turso_url)
    if cache_key in _SEEDED_TARGETS and (use_turso or db_path.exists()):
        return
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) AS c FROM rate_snapshots").fetchone()["c"]
        if count >= len(SEED_RATES):
            _SEEDED_TARGETS.add(cache_key)
            return
        rows_to_insert = [
            (
                row["bank_id"],
                row["bank_name"],
                row["tier"],
                row["tenure_label"],
                row["tenure_months"],
                row["fd_rate"],
                row["senior_fd_rate"],
                row["rd_rate"],
                row["senior_rd_rate"],
                row["is_special"],
                now,
            )
            for row in SEED_RATES
        ]
        conn.executemany(
            """
            INSERT OR IGNORE INTO rate_snapshots
            (bank_id, bank_name, tier, tenure_label, tenure_months, fd_rate, senior_fd_rate,
             rd_rate, senior_rd_rate, is_special_tenure, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows_to_insert,
        )
        _SEEDED_TARGETS.add(cache_key)


def get_all_rates(tier: str | None = None, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    use_turso = is_turso_active(db_path)
    turso_url = (os.environ.get("VAULTSTEP_TURSO_URL", "").strip() or TURSO_URL) if use_turso else ""
    cache_key = (str(db_path), use_turso, turso_url)
    now_ts = time.monotonic()
    cached = _RATES_CACHE.get(cache_key)
    if cached and (now_ts - cached[0]) < _RATES_CACHE_TTL_SEC and (use_turso or db_path.exists()):
        all_rows = [dict(r) for r in cached[1]]
    else:
        with get_connection(db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM rate_snapshots ORDER BY tenure_months ASC, fd_rate DESC"
            ).fetchall()
            all_rows = [dict(r) for r in rows]
        if len(all_rows) < len(SEED_RATES):
            seed_rates_if_empty(db_path)
            with get_connection(db_path) as conn:
                rows = conn.execute(
                    "SELECT * FROM rate_snapshots ORDER BY tenure_months ASC, fd_rate DESC"
                ).fetchall()
                all_rows = [dict(r) for r in rows]
        else:
            _SEEDED_TARGETS.add(cache_key)
        _RATES_CACHE[cache_key] = (now_ts, [dict(r) for r in all_rows])

    if tier and tier in ("PSU", "PRIVATE", "SFB"):
        return [r for r in all_rows if r.get("tier") == tier]
    return all_rows


def get_best_rate_for_tenure(
    target_months: int,
    product: str,  # "FD" or "RD"
    allowed_tiers: list[str],
    senior_citizen: bool,
    exclude_banks: set[str] | None = None,
    selected_banks: list[str] | None = None,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    """Select the highest-yielding rate entry matching bank, tenure & tier constraints."""
    rates = get_all_rates(db_path=db_path)
    exclude_banks = exclude_banks or set()
    if selected_banks:
        pool = [r for r in rates if r["bank_id"] in selected_banks] or rates
    else:
        pool = [r for r in rates if r["tier"] in allowed_tiers] or rates

    candidates = [r for r in pool if r["bank_id"] not in exclude_banks]
    if not candidates:
        candidates = pool

    rate_col = (
        ("senior_fd_rate" if senior_citizen else "fd_rate")
        if product == "FD"
        else ("senior_rd_rate" if senior_citizen else "rd_rate")
    )

    # Prefer tenures close to target_months; break ties by highest rate
    def score(row: dict[str, Any]) -> tuple[float, float]:
        dist = abs(row["tenure_months"] - target_months)
        # Allow special tenures (13-18M) to compete strongly for 12M-24M buckets
        return (row[rate_col] - dist * 0.04, row[rate_col])

    best = max(candidates, key=score)
    return {
        **best,
        "applied_rate": round(float(best[rate_col]), 2),
        "product": product,
    }


def simulate_rate_change(bank_id: str, delta_bps: int, db_path: Path = DB_PATH, dry_run: bool = False) -> dict[str, Any]:
    """Adjust a bank's FD/RD rates by delta_bps (e.g. +25 or -25) and trigger matching user alerts."""
    seed_rates_if_empty(db_path)
    delta_pct = round(delta_bps / 100.0, 2)
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        c_rows, c_alerts = _execute_batch(
            conn,
            [
                (
                    "SELECT id, bank_name, fd_rate, senior_fd_rate, rd_rate, senior_rd_rate FROM rate_snapshots WHERE bank_id = ?",
                    (bank_id,),
                ),
                (
                    "SELECT id, owner_key, direction, target_rate FROM rate_alerts WHERE bank_id = ? AND status = 'ACTIVE'",
                    (bank_id,),
                ),
            ],
        )
        rows = c_rows.fetchall()
        alerts = c_alerts.fetchall()
        if not rows:
            raise ValueError(f"Unknown bank_id: {bank_id}")

        bank_name = rows[0]["bank_name"]
        max_new_fd = 0.0
        write_stmts: list[tuple[str, tuple[Any, ...]]] = []
        for row in rows:
            new_fd = round(max(3.0, min(11.0, row["fd_rate"] + delta_pct)), 2)
            new_s_fd = round(max(3.5, min(11.5, row["senior_fd_rate"] + delta_pct)), 2)
            new_rd = round(max(3.0, min(11.0, row["rd_rate"] + delta_pct)), 2)
            new_s_rd = round(max(3.5, min(11.5, row["senior_rd_rate"] + delta_pct)), 2)
            max_new_fd = max(max_new_fd, new_fd)
            write_stmts.append(
                (
                    """
                    UPDATE rate_snapshots
                    SET fd_rate = ?, senior_fd_rate = ?, rd_rate = ?, senior_rd_rate = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (new_fd, new_s_fd, new_rd, new_s_rd, now, row["id"]),
                )
            )

        triggered_count = 0
        triggered_alerts: list[dict[str, Any]] = []
        for alert in alerts:
            hit = (
                (alert["direction"] == "ABOVE_OR_EQUAL" and max_new_fd >= alert["target_rate"])
                or (alert["direction"] == "BELOW_OR_EQUAL" and max_new_fd <= alert["target_rate"])
            )
            if hit:
                direction_word = "rose to" if delta_pct >= 0 else "dropped to"
                msg = (
                    f"{bank_name} peak FD rate {direction_word} {max_new_fd:.2f}% p.a. "
                    f"(alert threshold {alert['target_rate']:.2f}%)."
                )
                write_stmts.append(
                    (
                        """
                        UPDATE rate_alerts
                        SET status = 'TRIGGERED', triggered_message = ?, triggered_at = ?
                        WHERE id = ?
                        """,
                        (msg, now, alert["id"]),
                    )
                )
                triggered_count += 1
                triggered_alerts.append(
                    {
                        "alert_id": int(alert["id"]),
                        "owner_key": alert["owner_key"],
                        "bank_name": bank_name,
                        "message": msg,
                    }
                )
        if write_stmts and not dry_run:
            _execute_batch(conn, write_stmts)

    _RATES_CACHE.clear()
    return {
        "bank_id": bank_id,
        "bank_name": bank_name,
        "delta_bps": delta_bps,
        "new_peak_fd_rate": max_new_fd,
        "alerts_triggered": triggered_count,
        "triggered_alerts": triggered_alerts,
    }


def get_policy_summary(policy_stance: str, senior_citizen: bool) -> dict[str, Any]:
    profile = POLICY_PROFILES.get(policy_stance, POLICY_PROFILES["HOLD_NEUTRAL"])
    tds_limit = TDS_THRESHOLD_SENIOR_INR if senior_citizen else TDS_THRESHOLD_REGULAR_INR
    return {
        "policy_stance": policy_stance,
        "label": profile["label"],
        "rbi_repo_context": profile["rbi_repo_context"],
        "strategy_bias": profile["strategy_bias"],
        "dicgc_limit_inr": DICGC_INSURANCE_CAP_INR,
        "tds_threshold_inr": tds_limit,
        "tds_note": (
            f"Section 194A TDS applies at 10% (with PAN) if annual bank interest exceeds "
            f"₹{tds_limit:,.0f} per bank ({'Senior Citizen' if senior_citizen else 'Regular Citizen'})."
        ),
    }
