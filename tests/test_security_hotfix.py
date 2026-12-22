"""Security hotfix tests: public simulate is read-only; no public ADMIN/SUPERADMIN registration."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.pop("VAULTSTEP_TURSO_URL", None)
os.environ.pop("VAULTSTEP_TURSO_TOKEN", None)

from app.db import get_connection, init_db, is_turso_active
from app.rates_policy import seed_rates_if_empty, simulate_rate_change
from app.security import SlidingWindowRateLimiter
from tests._helpers import seed_superadmin
from tests.test_security_and_api import _InMemoryHandler, _parse_raw_http_response


class TestSecurityHotfix(unittest.TestCase):
    def setUp(self) -> None:
        self.assertFalse(is_turso_active(), "Tests must never run against Turso")
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "hotfix.db"
        init_db(self.db_path)
        seed_rates_if_empty(self.db_path)
        self.server_obj = SimpleNamespace(
            db_path=self.db_path,
            rate_limiter=SlidingWindowRateLimiter(max_requests=120, window_seconds=60),
            auth_rate_limiter=SlidingWindowRateLimiter(max_requests=30, window_seconds=60),
            admin_rate_limiter=SlidingWindowRateLimiter(max_requests=30, window_seconds=60),
            quiet=True,
        )
        self.cookies: dict[str, str] = {}

    def tearDown(self) -> None:
        self.tmp.cleanup()

    # -- tiny in-memory HTTP client -------------------------------------------------
    def _cookie(self) -> str:
        return "Cookie: " + "; ".join(f"{k}={v}" for k, v in self.cookies.items()) + "\r\n" if self.cookies else ""

    def _call(self, method: str, path: str, payload: dict | None = None, csrf: str = "") -> tuple[int, dict]:
        body = json.dumps(payload).encode() if payload is not None else b""
        head = f"{method} {path} HTTP/1.1\r\nHost: localhost\r\n"
        if payload is not None:
            head += f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\nX-CSRF-Token: {csrf}\r\n"
        h = _InMemoryHandler((head + self._cookie() + "\r\n").encode() + body, self.server_obj)
        status, _, sc, resp = _parse_raw_http_response(h.wfile.getvalue())
        for c in sc:
            k, v = c.split(";", 1)[0].split("=", 1)
            self.cookies[k.strip()] = v.strip()
        return status, json.loads(resp.decode())

    def _rates(self) -> list[tuple]:
        with get_connection(self.db_path) as conn:
            return [tuple(r) for r in conn.execute("SELECT bank_id, tenure_months, fd_rate, rd_rate, updated_at FROM rate_snapshots ORDER BY id").fetchall()]

    def _outbox_count(self) -> int:
        with get_connection(self.db_path) as conn:
            return int(conn.execute("SELECT COUNT(*) FROM notification_outbox").fetchone()[0])

    def _admin_count(self) -> int:
        with get_connection(self.db_path) as conn:
            return int(conn.execute("SELECT COUNT(*) FROM users WHERE role IN ('ADMIN','SUPERADMIN')").fetchone()[0])

    # -- tests ----------------------------------------------------------------------
    def test_simulate_rate_change_dry_run_leaves_db_unchanged(self) -> None:
        before = self._rates()
        simulate_rate_change("sbi", 50, db_path=self.db_path, dry_run=True)
        self.assertEqual(before, self._rates())

    def test_guest_simulate_endpoint_is_read_only_and_sends_nothing(self) -> None:
        _, sess = self._call("GET", "/api/session")
        csrf = sess["csrf_token"]
        # A rate alert that WOULD fire if the simulation were persisted.
        self._call("POST", "/api/alerts", {"bank_id": "sbi", "direction": "ABOVE_OR_EQUAL", "target_rate": 7.0}, csrf)
        before, outbox = self._rates(), self._outbox_count()
        status, body = self._call("POST", "/api/rates/simulate", {"bank_id": "sbi", "delta_bps": 150}, csrf)
        self.assertEqual(status, 200)
        self.assertIn("simulation", body)
        self.assertNotIn("triggered_alerts", body["simulation"])
        self.assertEqual(before, self._rates(), "guest simulate must not modify rate_snapshots")
        self.assertEqual(outbox, self._outbox_count(), "guest simulate must not dispatch notifications")

    def test_guest_cannot_publish_rates(self) -> None:
        _, sess = self._call("GET", "/api/session")
        before = self._rates()
        status, _ = self._call("POST", "/api/admin/rates/update", {"bank_id": "sbi", "delta_bps": 50}, sess["csrf_token"])
        self.assertEqual(status, 403)
        self.assertEqual(before, self._rates())

    def login_as(self, username: str, role: str = "USER", **kwargs) -> str:
        from tests._helpers import login_cookie_jar
        return login_cookie_jar(self.db_path, self.cookies, lambda: self._call("GET", "/api/session"), username, role, **kwargs)

    def test_password_registration_and_login_no_longer_exist(self) -> None:
        _, sess = self._call("GET", "/api/session")
        for path in ("/api/auth/register", "/api/auth/login"):
            status, _ = self._call("POST", path, {"username": "evil", "role": "SUPERADMIN", "password": "Evil12345"}, sess["csrf_token"])
            self.assertEqual(status, 404, path)
        self.assertEqual(self._admin_count(), 0)

    def test_seeded_superadmin_can_still_publish_rates(self) -> None:
        from tests._helpers import mark_reauth
        csrf = self.login_as("owner", "SUPERADMIN")
        before = self._rates()
        status, body = self._call("POST", "/api/admin/rates/update", {"bank_id": "sbi", "delta_bps": 25}, csrf)
        self.assertEqual((status, body.get("code")), (401, "reauth_required"))
        self.assertEqual(before, self._rates(), "nothing is published without a fresh re-login")
        mark_reauth(self.db_path, self.cookies["vaultstep_sid"])
        status, body = self._call("POST", "/api/admin/rates/update", {"bank_id": "sbi", "delta_bps": 25}, csrf)
        self.assertEqual(status, 200)
        self.assertEqual(body["updated_by"], "owner")
        self.assertNotEqual(before, self._rates(), "official publish must persist")

    def test_ordinary_user_cannot_publish_rates(self) -> None:
        csrf = self.login_as("plain_user")
        before = self._rates()
        status, _ = self._call("POST", "/api/admin/rates/update", {"bank_id": "sbi", "delta_bps": 25}, csrf)
        self.assertEqual(status, 403)
        self.assertEqual(before, self._rates())


if __name__ == "__main__":
    unittest.main()
