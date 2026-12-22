"""Unit & integration tests for Agentic Copilot, Gemini Interactions tools, and Equity XLS Bridge."""

from __future__ import annotations

import base64
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.agent_engine import (
    SEBI_EDUCATION_WARNING,
    analyze_equity_wealth_bridge,
    calculate_break_vs_hold,
    parse_holdings_file,
)
from app.db import init_db
from app.rates_policy import seed_rates_if_empty
from app.security import SlidingWindowRateLimiter, ValidationError
from app.server import VaultStepHandler


class _MemHandler(VaultStepHandler):
    def __init__(self, raw_request: bytes, server_obj: SimpleNamespace) -> None:
        self.rfile = io.BytesIO(raw_request)
        self.wfile = io.BytesIO()
        self.client_address = ("127.0.0.1", 0)
        self.server = server_obj
        self.request_version = "HTTP/1.1"
        self.close_connection = True
        self.raw_requestline = self.rfile.readline()
        self.error_code = self.error_message = None
        if self.parse_request():
            if self.command == "POST":
                self.do_POST()
            else:
                self.do_GET()


def _parse_resp(raw: bytes) -> tuple[int, list[str], bytes]:
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    status = int(lines[0].split(" ")[1])
    sc = [ln.split(":", 1)[1].strip() for ln in lines[1:] if ln.lower().startswith("set-cookie:")]
    return status, sc, body


def _make_sample_xlsx_bytes() -> bytes:
    """Create a real minimal .xlsx Office Open XML spreadsheet in memory."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "xl/sharedStrings.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<si><t>Symbol</t></si>"
            "<si><t>Company</t></si>"
            "<si><t>Quantity</t></si>"
            "<si><t>Avg Price</t></si>"
            "<si><t>LTP</t></si>"
            "<si><t>Buy Date</t></si>"
            "<si><t>PAN</t></si>"
            "<si><t>HDFCBANK</t></si>"
            "<si><t>HDFC Bank Ltd</t></si>"
            "<si><t>2024-04-10</t></si>"
            "<si><t>IGNORED_COL</t></si>"
            "<si><t>TCS</t></si>"
            "<si><t>=cmd|calc</t></si>"
            "<si><t>2026-08-01</t></si>"
            "</sst>",
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData>"
            '<row r="1">'
            '<c r="A1" t="s"><v>0</v></c>'
            '<c r="B1" t="s"><v>1</v></c>'
            '<c r="C1" t="s"><v>2</v></c>'
            '<c r="D1" t="s"><v>3</v></c>'
            '<c r="E1" t="s"><v>4</v></c>'
            '<c r="F1" t="s"><v>5</v></c>'
            '<c r="G1" t="s"><v>6</v></c>'
            "</row>"
            '<row r="2">'
            '<c r="A2" t="s"><v>7</v></c>'
            '<c r="B2" t="s"><v>8</v></c>'
            '<c r="C2"><v>100</v></c>'
            '<c r="D2"><v>1500</v></c>'
            '<c r="E2"><v>1800</v></c>'
            '<c r="F2" t="s"><v>9</v></c>'
            '<c r="G2" t="s"><v>10</v></c>'
            "</row>"
            '<row r="3">'
            '<c r="A3" t="s"><v>11</v></c>'
            '<c r="B3" t="s"><v>12</v></c>'
            '<c r="C3"><v>50</v></c>'
            '<c r="D3"><v>3800</v></c>'
            '<c r="E3"><v>4100</v></c>'
            '<c r="F3" t="s"><v>13</v></c>'
            "</row>"
            "</sheetData>"
            "</worksheet>",
        )
    return buf.getvalue()


class TestAgentAndEquity(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        init_db(self.db_path)
        seed_rates_if_empty(self.db_path)
        self.server_obj = SimpleNamespace(
            db_path=self.db_path,
            rate_limiter=SlidingWindowRateLimiter(120, 60),
            auth_rate_limiter=SlidingWindowRateLimiter(20, 60),
            admin_rate_limiter=SlidingWindowRateLimiter(30, 60),
            quiet=True,
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _new_client(self):
        cookies: dict[str, str] = {}

        def req(method: str, path: str, body: dict | None = None, csrf: str | None = None):
            ck = "; ".join(f"{k}={v}" for k, v in cookies.items())
            ck_hdr = f"Cookie: {ck}\r\n" if ck else ""
            if method == "POST":
                b = json.dumps(body or {}).encode("utf-8")
                c_hdr = f"X-CSRF-Token: {csrf}\r\n" if csrf else ""
                raw = (
                    f"POST {path} HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
                    f"Content-Length: {len(b)}\r\n{c_hdr}{ck_hdr}\r\n"
                ).encode("utf-8") + b
            else:
                raw = f"GET {path} HTTP/1.1\r\nHost: localhost\r\n{ck_hdr}\r\n".encode("utf-8")
            h = _MemHandler(raw, self.server_obj)
            st, sc, rbody = _parse_resp(h.wfile.getvalue())
            for item in sc:
                k, _, v = item.split(";", 1)[0].partition("=")
                cookies[k.strip()] = v.strip()
            return st, json.loads(rbody.decode("utf-8"))

        _, s = req("GET", "/api/session")
        return req, s["csrf_token"]

    def test_xlsx_parser_sanitizer_and_break_vs_hold(self) -> None:
        xlsx_b64 = base64.b64encode(_make_sample_xlsx_bytes()).decode("ascii")
        rows = parse_holdings_file("zerodha_holdings.xlsx", xlsx_b64, is_base64=True)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["symbol"], "HDFCBANK")
        self.assertEqual(rows[0]["sector"], "Banking")
        # Excel formula prefix '=' must be stripped
        self.assertFalse(rows[1]["company_name"].startswith("="))

        # PAN values inside CSV must be rejected under DPDP Act 2023
        with self.assertRaises(ValidationError):
            parse_holdings_file("bad.csv", "Symbol,Quantity,Avg Price,Notes\nINFY,10,1500,ABCDE1234F", is_base64=False)

        # Break-vs-hold math checks
        switch = calculate_break_vs_hold(500_000, old_rate_pct=5.25, remaining_months=24, penalty_pct=0.5, new_rate_pct=8.50, tax_slab_pct=20)
        self.assertEqual(switch["verdict"], "SWITCH_WORTHWHILE")
        self.assertGreater(switch["net_advantage_inr"], 0.0)

        hold = calculate_break_vs_hold(300_000, old_rate_pct=7.75, remaining_months=3, penalty_pct=1.0, new_rate_pct=7.90, tax_slab_pct=20)
        self.assertEqual(hold["verdict"], "HOLD_EXISTING")
        self.assertLess(hold["net_advantage_inr"], 0.0)

        bridge = analyze_equity_wealth_bridge(rows, deposits=[], tax_slab_pct=20.0, goal_prompt="Check LTCG")
        self.assertEqual(bridge["warning"], SEBI_EDUCATION_WARNING)
        self.assertGreater(bridge["summary"]["ltcg_gain_inr"], 0.0)
        self.assertGreater(bridge["summary"]["stcg_gain_inr"], 0.0)

    def test_equity_upload_idor_and_mocked_gemini_tool_agent(self) -> None:
        req_a, csrf_a = self._new_client()
        req_b, _ = self._new_client()

        xlsx_b64 = base64.b64encode(_make_sample_xlsx_bytes()).decode("ascii")
        st_up, up_body = req_a(
            "POST",
            "/api/equity/upload",
            {"filename": "my_stocks.xlsx", "content_b64": xlsx_b64, "goal": "Monitor earnings risk"},
            csrf=csrf_a,
        )
        self.assertEqual(st_up, 201)
        self.assertEqual(up_body["count"], 2)
        self.assertEqual(up_body["analysis"]["warning"], SEBI_EDUCATION_WARNING)

        # Horizontal IDOR isolation: Session B sees zero equity holdings
        st_b, b_body = req_b("GET", "/api/equity")
        self.assertEqual(st_b, 200)
        self.assertEqual(b_body["analysis"]["summary"]["holdings_count"], 0)

        # Offline multi-agent copilot break-vs-hold + equity response
        st_off, off_body = req_a(
            "POST",
            "/api/copilot/ask",
            {"prompt": "Should I break my 4 lakh FD at 6.5% with 6 months left and check my equity?", "include_live_search": False},
            csrf=csrf_a,
        )
        self.assertEqual(st_off, 200)
        self.assertEqual(off_body["copilot"]["engine"], "local_multi_agent")
        self.assertIn("break_vs_hold", off_body["copilot"]["tool_outputs"])
        self.assertIn("equity_analysis", off_body["copilot"]["tool_outputs"])

        # Mocked Gemini v1beta/interactions tool calling + Google Search grounding
        calls_seen: list[dict] = []

        def fake_gemini(payload: dict, api_key: str, timeout: float = 6.5):
            calls_seen.append(payload)
            if payload.get("tools") == [{"type": "google_search"}]:
                return {
                    "id": "int_search",
                    "steps": [
                        {
                            "type": "model_output",
                            "content": [
                                {
                                    "type": "text",
                                    "text": "HDFCBANK & TCS Q3 margin disclosures noted.",
                                    "annotations": [{"type": "url_citation", "url": "https://www.nseindia.com/quote", "title": "NSE India"}],
                                }
                            ],
                        }
                    ],
                }
            if len(calls_seen) == 1:
                return {
                    "id": "int_1",
                    "steps": [{"type": "function_call", "id": "fc_eq_1", "name": "analyze_equity_wealth_bridge", "arguments": {}}],
                }
            return {
                "id": "int_2",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [{"type": "text", "text": "Equity + FD analysis synthesized safely."}],
                    }
                ],
            }

        used_keys = []

        def recording_gemini(payload, api_key, timeout=6.5):
            used_keys.append(api_key)
            return fake_gemini(payload, api_key, timeout)

        with patch("app.agent_engine.GEMINI_API_KEY", "test-gem-key"), patch(
            "app.agent_engine._gemini_interactions_post", side_effect=recording_gemini
        ):
            # A visitor without their own key must never spend the operator's server key.
            st_g, g_body = req_a(
                "POST",
                "/api/copilot/ask",
                {"prompt": "Analyze my equity holdings and disclosures", "include_live_search": True},
                csrf=csrf_a,
            )
            self.assertEqual(st_g, 200)
            cp = g_body["copilot"]
            self.assertNotEqual(cp["engine"], "gemini_interactions")
            self.assertEqual(used_keys, [])
            self.assertTrue(cp.get("live_search_restricted"))
            self.assertEqual(len(cp["citations"]), 0)

            # A guest cannot bring their own key either (sign-in required), and nothing reaches Gemini.
            st_b, _ = req_a(
                "POST",
                "/api/copilot/ask",
                {"prompt": "Analyze my equity holdings and disclosures", "byok_gemini_key": "AIza" + "B" * 35},
                csrf=csrf_a,
            )
            self.assertEqual(st_b, 401)
            self.assertEqual(used_keys, [])

        # DPDP session reset clears equity_holdings too
        req_a("POST", "/api/session/reset", {}, csrf=csrf_a)
        _, after_reset = req_a("GET", "/api/equity")
        self.assertEqual(after_reset["analysis"]["summary"]["holdings_count"], 0)


if __name__ == "__main__":
    unittest.main()
