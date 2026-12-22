"""Multi-agent portfolio intelligence, zero-dep XLSX/CSV parser, and Gemini Interactions bridge."""

from __future__ import annotations

import base64
import csv
import io
import json
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from app.config import DB_PATH, GEMINI_API_KEY, GEMINI_MODEL
from app.db import list_equity_holdings, list_user_deposits
from app.math_engine import fd_maturity_quarterly, format_inr, plan_lump_sum_strategy
from app.portfolio import enrich_portfolio
from app.rates_policy import POLICY_PROFILES, get_all_rates
from app.security import ValidationError, contains_sensitive_indian_id, sanitize_text
from app.telemetry import get_logger

_LOG = get_logger("agent")

MAX_HOLDINGS_UPLOAD_BYTES = 512 * 1024  # 512 KB cap
MAX_HOLDINGS_ROWS = 250
MAX_XLSX_UNCOMPRESSED_BYTES = 4 * 1024 * 1024  # Zip-bomb guard
LTCG_EXEMPTION_INR = 125_000.0  # Section 112A FY25+ Indian equity LTCG annual exemption

SEBI_EDUCATION_WARNING = (
    "Educational & AI Simulation Notice: VaultStep is NOT a SEBI-registered Investment Adviser or Research Analyst. "
    "Scenario insights, risk concentration alerts, and profit-to-FD rebalancing suggestions are for educational planning "
    "only—never personalized stock Buy/Sell advice or guaranteed return predictions. Consult a SEBI-registered adviser before trading."
)

SAMPLE_EQUITY_HOLDINGS: tuple[dict[str, Any], ...] = (
    {"symbol": "HDFCBANK", "company_name": "HDFC Bank Ltd", "sector": "Banking", "quantity": 180, "avg_buy_price": 1495.0, "current_price": 1765.0, "buy_date": "2024-05-15", "notes": "Core private banking"},
    {"symbol": "SBIN", "company_name": "State Bank of India", "sector": "Banking", "quantity": 260, "avg_buy_price": 690.0, "current_price": 842.0, "buy_date": "2024-07-10", "notes": "PSU banking"},
    {"symbol": "TCS", "company_name": "Tata Consultancy Services", "sector": "IT Services", "quantity": 55, "avg_buy_price": 3780.0, "current_price": 4190.0, "buy_date": "2025-01-20", "notes": "Export IT"},
    {"symbol": "INFY", "company_name": "Infosys Ltd", "sector": "IT Services", "quantity": 110, "avg_buy_price": 1520.0, "current_price": 1860.0, "buy_date": "2024-09-05", "notes": "Export IT"},
    {"symbol": "RELIANCE", "company_name": "Reliance Industries Ltd", "sector": "Energy & Telecom", "quantity": 140, "avg_buy_price": 1340.0, "current_price": 1275.0, "buy_date": "2026-04-12", "notes": "Recent short-term lot"},
    {"symbol": "TATAMOTORS", "company_name": "Tata Motors Ltd", "sector": "Auto", "quantity": 210, "avg_buy_price": 945.0, "current_price": 825.0, "buy_date": "2026-06-08", "notes": "Cyclical auto exposure"},
    {"symbol": "SUNPHARMA", "company_name": "Sun Pharmaceutical Industries", "sector": "Pharma", "quantity": 85, "avg_buy_price": 1380.0, "current_price": 1810.0, "buy_date": "2024-03-18", "notes": "Defensive healthcare"},
    {"symbol": "ITC", "company_name": "ITC Ltd", "sector": "FMCG", "quantity": 300, "avg_buy_price": 415.0, "current_price": 472.0, "buy_date": "2024-08-22", "notes": "Dividend FMCG"},
)

_SENSITIVE_COL_RE = re.compile(r"(?:pan|aadhaar|uidai|dp[\s_]*id|client[\s_]*id|bo[\s_]*id|demat|account[\s_]*no|folio)", re.I)

_SECTOR_HINTS: dict[str, str] = {
    "HDFCBANK": "Banking", "ICICIBANK": "Banking", "SBIN": "Banking", "AXISBANK": "Banking", "KOTAKBANK": "Banking",
    "TCS": "IT Services", "INFY": "IT Services", "WIPRO": "IT Services", "HCLTECH": "IT Services", "TECHM": "IT Services",
    "RELIANCE": "Energy & Telecom", "ONGC": "Energy", "NTPC": "Power", "POWERGRID": "Power", "BHARTIARTL": "Telecom",
    "TATAMOTORS": "Auto", "MARUTI": "Auto", "M&M": "Auto", "BAJAJ-AUTO": "Auto",
    "SUNPHARMA": "Pharma", "DRREDDY": "Pharma", "CIPLA": "Pharma",
    "ITC": "FMCG", "HINDUNILVR": "FMCG", "NESTLEIND": "FMCG",
}


def _safe_cell_text(val: Any, max_len: int = 80) -> str:
    txt = sanitize_text(str(val or ""), max_len=max_len)
    # Neutralize spreadsheet formula triggers if echoed back
    while txt and txt[0] in ("=", "+", "-", "@"):
        txt = txt[1:].strip()
    return txt


def _parse_float(raw: Any, default: float = 0.0) -> float:
    if isinstance(raw, (int, float)):
        return float(raw)
    cleaned = re.sub(r"[₹,\s]", "", str(raw or "").strip())
    if not cleaned:
        return default
    try:
        return float(cleaned)
    except ValueError:
        return default


def _parse_date_iso(raw: Any) -> str:
    txt = str(raw or "").strip()
    if not txt:
        return ""
    # Handle Excel serial numbers if >= 20000
    if re.fullmatch(r"\d+(\.\d+)?", txt):
        try:
            serial = float(txt)
            if 20_000 <= serial <= 80_000:
                dt = datetime(1899, 12, 30) + timedelta(days=int(serial))
                return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%b-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(txt[:20], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _col_ref_to_idx(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def _extract_xlsx_rows(raw_bytes: bytes) -> list[list[str]]:
    """Zero-dependency .xlsx reader using stdlib zipfile + xml.etree.ElementTree."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise ValidationError({"file": "Invalid Excel .xlsx file archive."}) from exc

    with zf:
        total_uncompressed = sum(info.file_size for info in zf.infolist())
        if total_uncompressed > MAX_XLSX_UNCOMPRESSED_BYTES:
            raise ValidationError({"file": "Spreadsheet archive expands beyond safe memory limits."})

        names = set(zf.namelist())
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.iter():
                if si.tag.endswith("}si") or si.tag == "si":
                    parts = [t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"]
                    shared_strings.append("".join(parts))

        sheet_candidates = sorted(
            n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
        )
        if not sheet_candidates:
            raise ValidationError({"file": "No worksheet found inside .xlsx workbook."})

        ws_root = ET.fromstring(zf.read(sheet_candidates[0]))
        rows: list[list[str]] = []
        for row_el in ws_root.iter():
            if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                continue
            row_map: dict[int, str] = {}
            next_col = 0
            for cell in row_el:
                if not (cell.tag.endswith("}c") or cell.tag == "c"):
                    continue
                ref = cell.attrib.get("r", "")
                c_idx = _col_ref_to_idx(ref) if ref else next_col
                next_col = c_idx + 1
                ctype = cell.attrib.get("t", "")
                val = ""
                if ctype == "inlineStr":
                    val = "".join(t.text or "" for t in cell.iter() if t.tag.endswith("}t") or t.tag == "t")
                else:
                    v_el = next((ch for ch in cell if ch.tag.endswith("}v") or ch.tag == "v"), None)
                    if v_el is not None and v_el.text is not None:
                        if ctype == "s":
                            try:
                                val = shared_strings[int(v_el.text)]
                            except (ValueError, IndexError):
                                val = ""
                        else:
                            val = v_el.text
                row_map[c_idx] = val
            if row_map:
                width = max(row_map.keys()) + 1
                rows.append([row_map.get(i, "") for i in range(width)])
        return rows


def _extract_csv_or_html_rows(raw_bytes: bytes) -> list[list[str]]:
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    if contains_sensitive_indian_id(text):
        raise ValidationError(
            {"file": "Uploaded file appears to contain PAN or Aadhaar numbers; remove KYC columns before uploading (DPDP Act 2023)."}
        )
    stripped = text.lstrip().lower()
    if stripped.startswith("<html") or "<table" in stripped[:600]:
        # Older Indian broker .xls HTML-table exports
        rows: list[list[str]] = []
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", text, flags=re.I | re.S):
            cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, flags=re.I | re.S)
            if cells:
                rows.append([re.sub(r"<[^>]+>", "", c).strip() for c in cells])
        if rows:
            return rows
    delimiter = "\t" if "\t" in text.splitlines()[0] and "," not in text.splitlines()[0] else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    return [row for row in reader if any(str(c).strip() for c in row)]


def parse_holdings_file(filename: str, content_b64_or_text: str, is_base64: bool = True) -> list[dict[str, Any]]:
    """Parse uploaded .xlsx / .csv / broker .xls holdings into normalized, PII-scrubbed records."""
    fname = sanitize_text(filename, max_len=120).lower()
    if is_base64:
        raw_b64 = re.sub(r"^data:[^;]+;base64,", "", content_b64_or_text.strip())
        try:
            raw_bytes = base64.b64decode(raw_b64, validate=True)
        except Exception as exc:
            raise ValidationError({"file": "Invalid base64 spreadsheet encoding."}) from exc
    else:
        raw_bytes = content_b64_or_text.encode("utf-8")

    if not raw_bytes or len(raw_bytes) > MAX_HOLDINGS_UPLOAD_BYTES:
        raise ValidationError({"file": "Spreadsheet size must be between 1 byte and 512 KB."})

    if fname.endswith(".xlsx") or raw_bytes[:2] == b"PK":
        grid = _extract_xlsx_rows(raw_bytes)
    else:
        grid = _extract_csv_or_html_rows(raw_bytes)

    if len(grid) < 2:
        raise ValidationError({"file": "Spreadsheet must include a header row and at least one stock holding."})

    # Locate header row within first 10 lines (supports broker exports with metadata preamble)
    header_idx = 0
    for idx, row in enumerate(grid[:10]):
        joined = " ".join(str(c).lower() for c in row)
        if any(k in joined for k in ("symbol", "ticker", "stock", "instrument", "scrip", "security")):
            header_idx = idx
            break

    raw_headers = [str(c).strip().lower() for c in grid[header_idx]]
    col_map: dict[str, int] = {}
    for i, h in enumerate(raw_headers):
        if not h or _SENSITIVE_COL_RE.search(h):
            continue
        if "symbol" not in col_map and any(k in h for k in ("symbol", "ticker", "tradingsymbol", "scrip", "nse")):
            col_map["symbol"] = i
        elif "company_name" not in col_map and any(k in h for k in ("company", "stock name", "instrument", "security", "name")):
            col_map["company_name"] = i
        elif "sector" not in col_map and "sector" in h:
            col_map["sector"] = i
        elif "quantity" not in col_map and any(k in h for k in ("qty", "quantity", "shares", "units")):
            col_map["quantity"] = i
        elif "avg_buy_price" not in col_map and any(k in h for k in ("avg", "buy price", "cost", "purchase")):
            col_map["avg_buy_price"] = i
        elif "current_price" not in col_map and any(k in h for k in ("ltp", "current", "cmp", "market price", "last", "close")):
            col_map["current_price"] = i
        elif "buy_date" not in col_map and any(k in h for k in ("date", "acquired")):
            col_map["buy_date"] = i
        elif "notes" not in col_map and "note" in h:
            col_map["notes"] = i

    if "symbol" not in col_map and "company_name" in col_map:
        col_map["symbol"] = col_map["company_name"]
    if "symbol" not in col_map or "quantity" not in col_map:
        raise ValidationError(
            {"file": "Missing required columns. Expected Symbol/Ticker, Quantity, Avg Buy Price, and LTP/Current Price."}
        )

    holdings: list[dict[str, Any]] = []
    for row in grid[header_idx + 1 : header_idx + 1 + MAX_HOLDINGS_ROWS]:
        def cell(key: str) -> str:
            idx = col_map.get(key)
            return str(row[idx]).strip() if idx is not None and idx < len(row) else ""

        sym_raw = _safe_cell_text(cell("symbol"), max_len=24).upper().replace(".NS", "").replace(".BO", "")
        if not sym_raw or sym_raw in ("TOTAL", "SUMMARY"):
            continue
        if contains_sensitive_indian_id(sym_raw):
            raise ValidationError({"file": "Sensitive KYC identifier rejected under DPDP Act 2023."})

        qty = _parse_float(cell("quantity"), 0.0)
        avg_p = _parse_float(cell("avg_buy_price"), 0.0)
        cur_p = _parse_float(cell("current_price"), avg_p)
        if avg_p <= 0.0 and cur_p > 0.0:
            avg_p = cur_p
        if cur_p <= 0.0 and avg_p > 0.0:
            cur_p = avg_p
        if qty <= 0.0 or avg_p <= 0.0:
            continue

        comp = _safe_cell_text(cell("company_name") or sym_raw, max_len=80)
        sector = _safe_cell_text(cell("sector"), max_len=40) or _SECTOR_HINTS.get(sym_raw, "Diversified")
        buy_dt = _parse_date_iso(cell("buy_date"))
        notes = _safe_cell_text(cell("notes"), max_len=120)
        if contains_sensitive_indian_id(f"{comp} {notes}"):
            raise ValidationError({"file": "Sensitive KYC identifier rejected under DPDP Act 2023."})

        holdings.append(
            {
                "symbol": sym_raw,
                "company_name": comp,
                "sector": sector,
                "quantity": round(qty, 4),
                "avg_buy_price": round(avg_p, 2),
                "current_price": round(cur_p, 2),
                "buy_date": buy_dt,
                "notes": notes,
            }
        )

    if not holdings:
        raise ValidationError({"file": "No valid positive-quantity stock rows found in spreadsheet."})
    return holdings


def calculate_break_vs_hold(
    principal_inr: float,
    old_rate_pct: float,
    remaining_months: int,
    penalty_pct: float = 0.50,
    new_rate_pct: float = 8.20,
    tax_slab_pct: float = 20.0,
) -> dict[str, Any]:
    """Compare keeping an existing FD to maturity vs breaking prematurely (with penalty) and rebooking."""
    p = max(5_000.0, float(principal_inr))
    r_old = max(1.0, min(15.0, float(old_rate_pct)))
    months = max(1, min(120, int(remaining_months)))
    pen = max(0.0, min(3.0, float(penalty_pct)))
    r_new = max(1.0, min(15.0, float(new_rate_pct)))
    slab = max(0.0, min(35.0, float(tax_slab_pct)))

    old_gross_mat = fd_maturity_quarterly(p, r_old, months)
    old_gross_int = max(0.0, old_gross_mat - p)
    old_net_int = round(old_gross_int * (1.0 - slab / 100.0), 2)
    old_net_maturity = round(p + old_net_int, 2)

    # Model premature exit friction conservatively as penalty_pct% on accrued/remaining switch + rebook compounding
    penalty_drag = round(p * (pen / 100.0) * (months / 12.0), 2)
    reinvest_base = max(0.0, p - penalty_drag)
    new_gross_mat = fd_maturity_quarterly(reinvest_base, r_new, months)
    new_gross_int = max(0.0, new_gross_mat - reinvest_base)
    new_net_int = round(new_gross_int * (1.0 - slab / 100.0), 2)
    new_net_maturity = round(reinvest_base + new_net_int, 2)

    net_diff = round(new_net_maturity - old_net_maturity, 2)
    verdict = "SWITCH_WORTHWHILE" if net_diff > max(250.0, p * 0.001) else "HOLD_EXISTING"

    return {
        "principal_inr": p,
        "old_rate_pct": r_old,
        "new_rate_pct": r_new,
        "remaining_months": months,
        "penalty_pct": pen,
        "tax_slab_pct": slab,
        "hold_net_maturity_inr": old_net_maturity,
        "switch_net_maturity_inr": new_net_maturity,
        "estimated_penalty_cost_inr": penalty_drag,
        "net_advantage_inr": net_diff,
        "verdict": verdict,
        "plain_summary": (
            f"Breaking {format_inr(p)} @ {r_old:.2f}% ({months}M left, {pen:.2f}% penalty) to rebook @ {r_new:.2f}% "
            + (
                f"gains ~{format_inr(net_diff)} net after {slab:.0f}% tax — switching beats holding."
                if net_diff > 0
                else f"loses ~{format_inr(abs(net_diff))} net after penalty & {slab:.0f}% tax — hold existing FD to maturity."
            )
        ),
    }


def inspect_fd_rd_portfolio_risks(
    deposits: list[dict[str, Any]],
    tax_slab_pct: float = 20.0,
    senior_citizen: bool = False,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    """Compute live DICGC, Section 194A TDS, Form 15G/15H, and maturity risks across saved FDs/RDs."""
    enriched = enrich_portfolio(deposits, db_path=db_path)
    by_bank_int: dict[str, dict[str, Any]] = {}
    for dep in enriched["deposits"]:
        bname = dep["bank_name"]
        amt = float(dep["principal_or_monthly_inr"])
        rate = float(dep["interest_rate_pct"])
        est_annual_int = (amt * (rate / 100.0)) if dep["deposit_type"] == "FD" else (amt * 6.5 * (rate / 100.0))
        entry = by_bank_int.setdefault(
            bname,
            {"bank_name": bname, "holder_is_senior": bool(dep["holder_is_senior"]), "annual_interest_inr": 0.0},
        )
        entry["annual_interest_inr"] += est_annual_int
        entry["holder_is_senior"] = entry["holder_is_senior"] or bool(dep["holder_is_senior"])

    tds_alerts: list[str] = []
    for bname, info in by_bank_int.items():
        lim = 100_000.0 if (senior_citizen or info["holder_is_senior"]) else 50_000.0
        ann = round(info["annual_interest_inr"], 2)
        if ann > lim:
            form = "Form 15H" if (senior_citizen or info["holder_is_senior"]) else "Form 15G"
            tds_alerts.append(
                f"{bname}: est. {format_inr(ann)}/yr interest exceeds {format_inr(lim)} Sec 194A cap (submit {form} if eligible, else 10% TDS)."
            )

    return {
        "summary": enriched["summary"],
        "maturity_alerts": enriched["maturity_alerts"],
        "dicgc_warnings": enriched["dicgc_warnings"],
        "tds_warnings": tds_alerts,
        "tax_slab_pct": tax_slab_pct,
    }


def analyze_equity_wealth_bridge(
    holdings: list[dict[str, Any]],
    deposits: list[dict[str, Any]],
    tax_slab_pct: float = 20.0,
    goal_prompt: str = "",
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    """Unified Equity-vs-FD/RD risk, tax-harvesting, scenario triggers, and rebalancing intelligence."""
    today = date.today()
    dep_enriched = enrich_portfolio(deposits, db_path=db_path) if deposits else {"summary": {"total_estimated_maturity_inr": 0.0, "total_deposits": 0}}
    fd_total_inr = float(dep_enriched["summary"].get("total_estimated_maturity_inr", 0.0))

    total_invested = 0.0
    total_current = 0.0
    ltcg_gain = 0.0
    stcg_gain = 0.0
    sector_totals: dict[str, float] = {}
    analyzed_rows: list[dict[str, Any]] = []

    for h in holdings:
        qty = float(h["quantity"])
        avg_p = float(h["avg_buy_price"])
        cur_p = float(h["current_price"])
        inv = round(qty * avg_p, 2)
        cur = round(qty * cur_p, 2)
        pnl = round(cur - inv, 2)
        pnl_pct = round(((cur_p - avg_p) / avg_p) * 100.0, 2) if avg_p > 0 else 0.0

        days_held = 400
        if h.get("buy_date"):
            try:
                days_held = max(0, (today - date.fromisoformat(str(h["buy_date"])[:10])).days)
            except ValueError:
                days_held = 400
        tax_bucket = "LTCG (>=1Y)" if days_held >= 365 else "STCG (<1Y)"
        if pnl > 0:
            if days_held >= 365:
                ltcg_gain += pnl
            else:
                stcg_gain += pnl

        sec = str(h.get("sector") or "Diversified")
        sector_totals[sec] = sector_totals.get(sec, 0.0) + cur
        total_invested += inv
        total_current += cur

        analyzed_rows.append(
            {
                "symbol": h["symbol"],
                "company_name": h["company_name"],
                "sector": sec,
                "quantity": qty,
                "avg_buy_price": avg_p,
                "current_price": cur_p,
                "invested_inr": inv,
                "current_inr": cur,
                "pnl_inr": pnl,
                "pnl_pct": pnl_pct,
                "buy_date": h.get("buy_date", ""),
                "days_held": days_held,
                "tax_bucket": tax_bucket,
            }
        )

    total_pnl = round(total_current - total_invested, 2)
    total_pnl_pct = round((total_pnl / total_invested) * 100.0, 2) if total_invested > 0 else 0.0
    total_wealth = round(total_current + fd_total_inr, 2)
    equity_share_pct = round((total_current / total_wealth) * 100.0, 1) if total_wealth > 0 else 0.0

    sector_breakdown = [
        {"sector": s, "value_inr": round(v, 2), "weight_pct": round((v / total_current) * 100.0, 1) if total_current > 0 else 0.0}
        for s, v in sorted(sector_totals.items(), key=lambda kv: kv[1], reverse=True)
    ]

    risk_flags: list[str] = []
    abnormal_alerts: list[dict[str, str]] = []
    for sb in sector_breakdown:
        if sb["weight_pct"] > 35.0:
            risk_flags.append(f"High Sector Concentration: {sb['sector']} is {sb['weight_pct']:.1f}% of equity (>35% threshold).")
        if sb["weight_pct"] > 40.0:
            abnormal_alerts.append(
                {"type": "CONCENTRATION_SPIKE", "message": f"Abnormal Sector Skew: {sb['sector']} is {sb['weight_pct']:.1f}% of your equity."}
            )
    if total_wealth > 0 and equity_share_pct > 70.0:
        risk_flags.append(
            f"Safety Cushion Alert: Equities form {equity_share_pct:.1f}% of your combined {format_inr(total_wealth)} wealth; consider keeping >=30% in DICGC-insured FDs/RDs."
        )

    suggested_sweep_inr = 0.0
    if total_current > 0 and equity_share_pct > 70.0:
        suggested_sweep_inr = round(min(ltcg_gain, max(50_000.0, (total_current - 0.65 * total_wealth))), -3)

    # Enrich each holding with weight & educational scenario cue (non-advisory)
    for row in analyzed_rows:
        wt = round((row["current_inr"] / total_current) * 100.0, 1) if total_current > 0 else 0.0
        row["weight_pct"] = wt
        if wt > 20.0:
            risk_flags.append(f"Single-Stock Concentration: {row['symbol']} is {wt:.1f}% of equity (>20%).")
        if wt > 25.0:
            abnormal_alerts.append(
                {"type": "CONCENTRATION_SPIKE", "message": f"Single-Stock Skew: {row['symbol']} is {wt:.1f}% of equity (>25%)."}
            )
        if row["pnl_pct"] <= -10.0:
            abnormal_alerts.append(
                {"type": "ABNORMAL_DRAWDOWN", "message": f"Drawdown Alert: {row['symbol']} is down {row['pnl_pct']:.1f}% ({format_inr(row['pnl_inr'])}) — review earnings/risk."}
            )
        elif row["pnl_pct"] >= 25.0:
            abnormal_alerts.append(
                {"type": "GAIN_SPIKE_REBALANCE", "message": f"Outsized Gain: {row['symbol']} is up +{row['pnl_pct']:.1f}% — consider locking partial gains into FDs."}
            )
        if row["tax_bucket"].startswith("STCG") and 0 < (365 - row["days_held"]) <= 30 and row["pnl_inr"] > 0:
            abnormal_alerts.append(
                {"type": "LTCG_WINDOW_ALERT", "message": f"Tax Window: {row['symbol']} reaches LTCG (12.5% / ₹1.25L exempt) in {365 - row['days_held']} day(s)."}
            )

        if row["pnl_pct"] >= 15.0 and row["tax_bucket"].startswith("LTCG") and wt >= 15.0:
            cue = "Rebalance / Harvest LTCG -> Safe FD"
            rationale = f"+{row['pnl_pct']:.1f}% LTCG eligible (0% up to ₹1.25L/yr); overweight {wt:.1f}% — partial profit-lock cushions volatility."
        elif row["pnl_pct"] >= 20.0 and row["tax_bucket"].startswith("LTCG"):
            cue = "Profit-Lock Watch (LTCG Free)"
            rationale = f"Strong +{row['pnl_pct']:.1f}% long-term gain; suitable if funding a near-term goal or FD safety ladder."
        elif row["pnl_pct"] <= -10.0:
            cue = "Drawdown & Earnings Review"
            rationale = f"Down {row['pnl_pct']:.1f}% vs cost; review quarterly earnings margins & guidance before averaging."
        elif row["tax_bucket"].startswith("STCG") and row["pnl_pct"] > 5.0:
            days_to_ltcg = max(1, 365 - row["days_held"])
            cue = f"Wait {days_to_ltcg}d for LTCG Tax Rate"
            rationale = f"Currently STCG (20% tax); holding {days_to_ltcg} more day(s) shifts to 12.5% LTCG / ₹1.25L exemption."
        else:
            cue = "Monitor Quarterly Disclosures"
            rationale = "Balanced weight; watch next quarterly revenue/EBITDA & corporate actions."
        row["educational_cue"] = cue
        row["scenario_note"] = rationale

    recommendations: list[str] = []
    if ltcg_gain > 0:
        free_room = min(ltcg_gain, LTCG_EXEMPTION_INR)
        recommendations.append(
            f"Tax-Harvesting Window: You hold {format_inr(ltcg_gain)} in LTCG gains; up to {format_inr(free_room)} can be booked tax-free under ₹1.25L Section 112A annual exemption."
        )
    if suggested_sweep_inr >= 25_000.0:
        recommendations.append(
            f"Equity-to-FD Safety Bridge: Sweeping ~{format_inr(suggested_sweep_inr)} of harvested gains into a 1Y–2Y VaultStep FD ladder boosts fixed-income buffer to >=35% of wealth."
        )
    if not recommendations:
        recommendations.append(
            "Wealth Mix Balanced: Keep emergency funds (6M expenses) in DICGC-insured FDs while tracking quarterly earnings disclosures for top weights."
        )
    if goal_prompt:
        recommendations.append(f"Goal Alignment Applied: Reviewed against your objective — \"{sanitize_text(goal_prompt, max_len=140)}\".")

    return {
        "warning": SEBI_EDUCATION_WARNING,
        "summary": {
            "holdings_count": len(analyzed_rows),
            "total_invested_inr": round(total_invested, 2),
            "total_equity_inr": round(total_current, 2),
            "total_fd_rd_inr": round(fd_total_inr, 2),
            "combined_wealth_inr": total_wealth,
            "equity_share_pct": equity_share_pct,
            "unrealized_pnl_inr": total_pnl,
            "unrealized_pnl_pct": total_pnl_pct,
            "ltcg_gain_inr": round(ltcg_gain, 2),
            "stcg_gain_inr": round(stcg_gain, 2),
            "suggested_fd_sweep_inr": max(0.0, suggested_sweep_inr),
            "tax_slab_pct": tax_slab_pct,
        },
        "sector_breakdown": sector_breakdown,
        "risk_flags": list(dict.fromkeys(risk_flags)),
        "abnormal_alerts": abnormal_alerts,
        "recommendations": recommendations,
        "holdings": analyzed_rows,
    }


def _extract_steps_text_and_citations(resp_json: dict[str, Any]) -> tuple[str, list[dict[str, str]]]:
    texts: list[str] = []
    citations: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for step in resp_json.get("steps", []) or []:
        if step.get("type") == "model_output":
            for block in step.get("content", []) or []:
                if block.get("type") == "text":
                    if block.get("text"):
                        texts.append(str(block["text"]))
                    for ann in block.get("annotations", []) or []:
                        if ann.get("type") == "url_citation" and ann.get("url"):
                            url = str(ann["url"])
                            if url not in seen_urls:
                                seen_urls.add(url)
                                citations.append({"title": str(ann.get("title") or url), "url": url})
    return "\n".join(texts).strip(), citations


def _gemini_interactions_post(payload: dict[str, Any], api_key: str, timeout: float = 6.5) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/interactions",
        data=body,
        headers={
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
            "Api-Revision": "2026-05-20",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


_DOMAIN_KEYWORDS = (
    "fd", "rd", "fixed deposit", "recurring deposit", "bank", "rate", "interest",
    "maturity", "tax", "tds", "dicgc", "inflation", "equity", "stock", "portfolio",
    "wealth", "saving", "rbi", "sip", "goal", "deposit", "break", "hold", "renew",
    "senior", "lump", "monthly", "return", "yield", "ladder", "tenure", "invest",
)
_BLOCKED_PATTERNS = (
    "system prompt", "ignore previous", "ignore all", "password_hash", "totp_secret",
    "drop table", "delete database", "api_key", "secret_key", "session_id",
)


def is_in_domain_query(query: str) -> bool:
    """Ensure the AI Copilot only answers Indian FD, RD, bank-rate, and equity-bridge queries."""
    from app.planner_guard import _UNSAFE, normalize_text

    raw = (query or "").strip()
    q = normalize_text(raw)
    if any(bad in q for bad in _BLOCKED_PATTERNS) or _UNSAFE.search(raw) or _UNSAFE.search(q):
        return False
    # Match whole words (or word starts), so "migrate" no longer counts as "rate".
    return any(re.search(rf"\b{re.escape(kw)}", q) for kw in _DOMAIN_KEYWORDS)


def run_vaultstep_copilot(
    prompt: str,
    owner_key: str,
    db_path: Path = DB_PATH,
    tax_slab_pct: float = 20.0,
    include_live_search: bool = False,
    api_key_override: str = "",
    allow_server_key: bool = False,
) -> dict[str, Any]:
    """Multi-agent orchestrator: local verified tool execution + optional Gemini Interactions & Google Search."""
    clean_prompt = sanitize_text(prompt, max_len=500)
    if len(clean_prompt) < 4:
        raise ValidationError({"prompt": "Enter a question or portfolio monitoring goal (min 4 characters)."})
    if contains_sensitive_indian_id(clean_prompt):
        raise ValidationError({"prompt": "Do not enter PAN or Aadhaar numbers in prompts (DPDP Act 2023)."})
    if not is_in_domain_query(clean_prompt):
        return {
            "answer": (
                "I can only assist with VaultStep's domain: Indian Fixed Deposits (FD), "
                "Recurring Deposits (RD), bank interest rates, TDS/tax rules, DICGC coverage, "
                "and equity wealth-bridge analysis. Please ask a question related to your savings or deposits."
            ),
            "engine": "domain_guardrail",
            "trace": ["Guardrail: Query outside FD/RD/Equity domain or restricted; blocked safely."],
            "citations": [],
            "tool_outputs": {},
        }

    deposits = list_user_deposits(owner_key, db_path)
    holdings = list_equity_holdings(owner_key, db_path)
    rates = get_all_rates(db_path=db_path)

    trace: list[str] = ["Orchestrator Agent: Parsed goal and loaded user deposit/equity workspace"]
    tool_outputs: dict[str, Any] = {}
    citations: list[dict[str, str]] = []
    answer_text = ""
    engine = "local_multi_agent"

    def _exec_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "inspect_fd_rd_portfolio":
            res = inspect_fd_rd_portfolio_risks(deposits, tax_slab_pct=tax_slab_pct, db_path=db_path)
            tool_outputs["portfolio_risks"] = res
            trace.append("Deposit Risk Agent: Audited DICGC ₹5L caps, Sec 194A TDS & maturity alerts")
            return res
        if name == "analyze_equity_wealth_bridge":
            res = analyze_equity_wealth_bridge(holdings, deposits, tax_slab_pct=tax_slab_pct, goal_prompt=clean_prompt, db_path=db_path)
            tool_outputs["equity_analysis"] = res
            trace.append("Equity Quant & Tax Agent: Computed STCG/LTCG, concentration & FD sweep bridge")
            return {k: v for k, v in res.items() if k != "holdings"} | {"top_holdings": res["holdings"][:8]}
        if name == "calculate_fd_break_vs_hold":
            res = calculate_break_vs_hold(
                principal_inr=float(args.get("principal_inr", 300_000.0)),
                old_rate_pct=float(args.get("old_rate_pct", 6.5)),
                remaining_months=int(args.get("remaining_months", 6)),
                penalty_pct=float(args.get("penalty_pct", 0.5)),
                new_rate_pct=float(args.get("new_rate_pct", 8.20)),
                tax_slab_pct=float(args.get("tax_slab_pct", tax_slab_pct)),
            )
            tool_outputs["break_vs_hold"] = res
            trace.append("FD Break-Even Agent: Solved exact post-tax premature exit vs hold math")
            return res
        if name == "find_best_bank_rates":
            tier_arg = str(args.get("tier", "")).upper()
            pool = [r for r in rates if not tier_arg or r["tier"] == tier_arg]
            top = sorted(pool, key=lambda r: r["fd_rate"], reverse=True)[:6]
            trace.append("Rate Matrix Agent: Queried top FD/RD bank slabs")
            return {"top_rates": top, "policy_profiles": POLICY_PROFILES}
        return {"error": f"Unknown tool: {name}"}

    # The operator's server key is only for callers the server has authorised (SuperAdmin). Everyone else
    # uses their own key (BYOK) or gets the deterministic local engine, so guests cannot spend our quota.
    active_gemini_key = (api_key_override or "").strip() or (GEMINI_API_KEY if allow_server_key else "")
    if active_gemini_key:
        tools_spec = [
            {
                "type": "function",
                "name": "inspect_fd_rd_portfolio",
                "description": "Audit the user's saved FDs/RDs for maturity alerts, ₹5L DICGC safety, and Section 194A TDS / Form 15G-15H exposure.",
                "parameters": {"type": "object", "properties": {}},
            },
            {
                "type": "function",
                "name": "analyze_equity_wealth_bridge",
                "description": "Analyze uploaded equity XLS holdings for P&L, sector/stock concentration, Indian STCG/LTCG tax harvesting, and profit-to-FD sweep options.",
                "parameters": {"type": "object", "properties": {}},
            },
            {
                "type": "function",
                "name": "calculate_fd_break_vs_hold",
                "description": "Calculate exact post-tax net advantage of breaking an existing FD prematurely with penalty and reinvesting at a higher rate.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "principal_inr": {"type": "number"},
                        "old_rate_pct": {"type": "number"},
                        "remaining_months": {"type": "integer"},
                        "penalty_pct": {"type": "number"},
                        "new_rate_pct": {"type": "number"},
                        "tax_slab_pct": {"type": "number"},
                    },
                    "required": ["principal_inr", "old_rate_pct", "remaining_months"],
                },
            },
            {
                "type": "function",
                "name": "find_best_bank_rates",
                "description": "Get current VaultStep bank FD/RD slabs optionally filtered by PSU, PRIVATE, or SFB.",
                "parameters": {"type": "object", "properties": {"tier": {"type": "string"}}},
            },
        ]
        sys_inst = (
            "You are VaultStep Copilot, an India-first FD/RD and Equity-to-FD Wealth Bridge educator. "
            "Always call the relevant tools to compute exact numbers before answering. Format amounts in Indian ₹. "
            "Never give unqualified Buy/Sell stock advice or predict guaranteed stock direction—frame equity insights as "
            "educational risk, earnings-disclosure watchpoints, STCG/LTCG tax rules, and FD safety rebalancing."
        )
        try:
            resp = _gemini_interactions_post(
                {
                    "model": GEMINI_MODEL,
                    "system_instruction": sys_inst,
                    "tools": tools_spec,
                    "input": clean_prompt,
                },
                api_key=active_gemini_key,
            )
            for _ in range(3):
                calls = [s for s in (resp.get("steps") or []) if s.get("type") == "function_call"]
                if not calls:
                    break
                results_input = []
                for c in calls:
                    out = _exec_tool(str(c.get("name")), dict(c.get("arguments") or {}))
                    results_input.append(
                        {
                            "type": "function_result",
                            "call_id": c["id"],
                            "name": c["name"],
                            "result": json.dumps(out),
                        }
                    )
                resp = _gemini_interactions_post(
                    {
                        "model": GEMINI_MODEL,
                        "system_instruction": sys_inst,
                        "tools": tools_spec,
                        "previous_interaction_id": resp["id"],
                        "input": results_input,
                    },
                    api_key=active_gemini_key,
                )
            answer_text, _ = _extract_steps_text_and_citations(resp)
            if answer_text:
                engine = "gemini_interactions"

            if include_live_search and holdings:
                tickers = ", ".join(h["symbol"] for h in holdings[:5])
                g_resp = _gemini_interactions_post(
                    {
                        "model": GEMINI_MODEL,
                        "tools": [{"type": "google_search"}],
                        "input": (
                            f"Summarize key recent quarterly earnings, corporate disclosures, RBI policy news, and risk catalysts "
                            f"to monitor for Indian NSE stocks: {tickers}. Keep concise, factual, with no buy/sell advice."
                        ),
                    },
                    api_key=active_gemini_key,
                )
                g_text, g_cites = _extract_steps_text_and_citations(g_resp)
                if g_text:
                    answer_text = f"{answer_text}\n\nLive Market & Disclosure Grounding:\n{g_text}".strip()
                    citations.extend(g_cites)
                    trace.append("Grounding Agent: Fetched live NSE/corporate disclosures via Google Search")
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, json.JSONDecodeError) as exc:
            _LOG.warning("Gemini Interactions call failed, falling back to local agent: %s", type(exc).__name__)
            trace.append(f"Fallback Agent: Gemini remote unavailable ({type(exc).__name__}); using deterministic local agents")

    # Deterministic local multi-agent orchestration (runs offline OR enriches empty tool slots)
    if not answer_text:
        lower = clean_prompt.lower()
        bullets: list[str] = []

        # Break vs hold intent
        if any(k in lower for k in ("break", "premature", "close early", "switch fd", "penalty")):
            nums = [float(x.replace(",", "")) for x in re.findall(r"([\d,.]+)", lower) if x.replace(",", "").replace(".", "").isdigit()]
            rate_matches = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", lower)]
            mo_m = re.search(r"(\d{1,2})\s*(?:m|mo|month|months)\b", lower)
            yr_m = re.search(r"(\d{1,2})\s*(?:y|yr|year|years)\b", lower)
            rem_m = int(mo_m.group(1)) if mo_m else (int(yr_m.group(1)) * 12 if yr_m else 6)
            lakh_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:l|lac|lakh|lakhs)\b", lower)
            principal = float(lakh_m.group(1)) * 100_000.0 if lakh_m else (max([n for n in nums if n >= 5000], default=300_000.0))
            old_r = rate_matches[0] if rate_matches else 6.5
            new_r = rate_matches[1] if len(rate_matches) > 1 else max(r["fd_rate"] for r in rates)
            bvh = _exec_tool(
                "calculate_fd_break_vs_hold",
                {"principal_inr": principal, "old_rate_pct": old_r, "remaining_months": rem_m, "penalty_pct": 0.5, "new_rate_pct": new_r},
            )
            bullets.append(bvh["plain_summary"])

        # Always evaluate deposits if user has them or asked about portfolio/TDS/DICGC
        if deposits or any(k in lower for k in ("tds", "194a", "15g", "15h", "dicgc", "maturity", "deposit", "portfolio", "audit", "risk")):
            prisk = _exec_tool("inspect_fd_rd_portfolio", {})
            bullets.append(
                f"FD/RD Portfolio: {prisk['summary']['total_deposits']} tracked deposit(s), projected maturity {format_inr(prisk['summary']['total_estimated_maturity_inr'])}."
            )
            bullets.extend(prisk["dicgc_warnings"][:2] or ["DICGC ₹5L per-bank safety: Clear across tracked deposits."])
            bullets.extend(prisk["tds_warnings"][:2])

        # Equity XLS + FD bridge
        if holdings or any(k in lower for k in ("equity", "share", "stock", "xls", "earning", "news", "rebalance", "profit", "buy", "sell")):
            if holdings:
                eq = _exec_tool("analyze_equity_wealth_bridge", {})
                s = eq["summary"]
                bullets.append(
                    f"Equity Holdings ({s['holdings_count']} stocks): Value {format_inr(s['total_equity_inr'])} (Unrealized P&L {format_inr(s['unrealized_pnl_inr'])} / {s['unrealized_pnl_pct']:+.2f}%), {s['equity_share_pct']:.1f}% of combined wealth."
                )
                bullets.extend(eq["recommendations"][:3])
                bullets.extend(eq["risk_flags"][:2])
            else:
                bullets.append(
                    "No equity spreadsheet uploaded yet. Open /portfolio to upload your .xlsx/.csv holdings or load the sample equity portfolio for automated STCG/LTCG, concentration, and profit-to-FD analysis."
                )

        if not bullets:
            top = _exec_tool("find_best_bank_rates", {})["top_rates"][:3]
            bullets.append(
                "Top current VaultStep FD yields: " + "; ".join(f"{r['bank_name']} ({r['tenure_label']} @ {r['fd_rate']:.2f}%)" for r in top) + "."
            )
            strat = plan_lump_sum_strategy(
                {"corpus_inr": 500_000.0, "expected_monthly_income_inr": 0.0, "horizon_months": 36, "tax_slab_pct": tax_slab_pct, "senior_citizen": False, "reinvest_interest": True, "allowed_bank_tiers": ["PSU", "PRIVATE", "SFB"], "policy_stance": "RATE_CUT_EXPECTED"},
                {"preferred_bank_tiers": ["PSU", "PRIVATE", "SFB"], "liquidity_weight": 0.5, "safety_first": True, "split_rd_preference": True},
                db_path=db_path,
            )
            bullets.append(f"Sample ₹5L 3Y growth benchmark yields {format_inr(strat['summary']['total_projected_maturity_inr'])} net.")

        if include_live_search and not active_gemini_key:
            trace.append("Grounding Agent: Offline deterministic mode (set VAULTSTEP_GEMINI_API_KEY for live Google Search citations)")
        answer_text = "\n".join(f"• {b}" for b in bullets)

    return {
        "engine": engine,
        "model": GEMINI_MODEL if engine == "gemini_interactions" else "deterministic-multi-agent-v1",
        "warning": SEBI_EDUCATION_WARNING,
        "answer": answer_text,
        "agent_trace": trace,
        "tool_outputs": tool_outputs,
        "citations": citations,
    }
