"""Tests for zero-dependency Turso Hrana HTTP pipeline client & DB switching."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.config import DB_PATH
from app.db import (
    connection_scope,
    count_admin_users,
    create_user_with_bootstrap,
    ensure_session,
    get_connection,
    get_preferences_with_owner,
    get_session_bundle,
    get_session_public_stats,
    init_db,
    is_turso_active,
    save_plan_interaction,
)
from app.rates_policy import get_all_rates, seed_rates_if_empty
from app.turso_client import (
    TursoConnection,
    decode_hrana_cell,
    encode_hrana_arg,
    normalize_turso_http_url,
)


class _FakeHTTPResponse:
    def __init__(self, body_dict: dict) -> None:
        self._raw = json.dumps(body_dict).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


class _MockHranaServer:
    """In-process Turso Hrana /v2/pipeline simulator backed by real local sqlite3."""

    def __init__(self, db_file: Path) -> None:
        self.db_file = db_file
        self.calls: list[dict] = []
        self.active_conn: sqlite3.Connection | None = None

    def handle_urlopen(self, req, timeout: float = 10.0):  # noqa: ARG002
        body = json.loads(req.data.decode("utf-8"))
        self.calls.append({"url": req.full_url, "auth": req.headers.get("Authorization"), "body": body})
        if self.active_conn is None:
            self.active_conn = sqlite3.connect(str(self.db_file), isolation_level=None)
            self.active_conn.row_factory = sqlite3.Row

        results = []
        closed = False
        for item in body.get("requests", []):
            rtype = item["type"]
            if rtype == "close":
                self.active_conn.close()
                self.active_conn = None
                closed = True
                results.append({"type": "ok", "response": {"type": "close"}})
                continue
            stmt = item["stmt"]
            sql = stmt["sql"]
            args = tuple(decode_hrana_cell(a) for a in stmt.get("args", []))
            try:
                cur = self.active_conn.execute(sql, args)
                cols = [{"name": d[0]} for d in (cur.description or [])]
                rows = [[encode_hrana_arg(v) for v in tuple(r)] for r in cur.fetchall()] if cur.description else []
                results.append(
                    {
                        "type": "ok",
                        "response": {
                            "type": "execute",
                            "result": {
                                "cols": cols,
                                "rows": rows,
                                "affected_row_count": cur.rowcount if cur.rowcount >= 0 else 0,
                                "last_insert_rowid": str(cur.lastrowid) if cur.lastrowid else None,
                            },
                        },
                    }
                )
            except sqlite3.Error as exc:
                results.append({"type": "error", "error": {"message": str(exc)}})

        return _FakeHTTPResponse(
            {
                "baton": None if closed else "baton-edge-1",
                "base_url": "https://db-edge.turso.io",
                "results": results,
            }
        )


class TestTursoAdapter(unittest.TestCase):
    def test_url_normalization_and_arg_roundtrip(self) -> None:
        self.assertEqual(
            normalize_turso_http_url("libsql://vaultstep-sachin.turso.io/"),
            "https://vaultstep-sachin.turso.io",
        )
        for sample in (None, True, False, 42, 7.45, "hello", b"\x01\x02"):
            encoded = encode_hrana_arg(sample)
            decoded = decode_hrana_cell(encoded)
            expected = int(sample) if isinstance(sample, bool) else sample
            self.assertEqual(decoded, expected)

    def test_turso_activation_guard_isolates_custom_db_paths(self) -> None:
        with patch.dict(
            os.environ,
            {"VAULTSTEP_TURSO_URL": "libsql://demo.turso.io", "VAULTSTEP_TURSO_TOKEN": "tok-123"},
        ):
            self.assertTrue(is_turso_active(DB_PATH))
            self.assertFalse(is_turso_active(Path("/tmp/some_other_test.db")))

    def test_turso_pipeline_full_app_lifecycle_and_integrity_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend_db = Path(tmp) / "turso_remote.db"
            sim = _MockHranaServer(backend_db)

            with patch("urllib.request.urlopen", side_effect=sim.handle_urlopen), patch.dict(
                os.environ,
                {"VAULTSTEP_TURSO_URL": "libsql://vaultstep-test.turso.io", "VAULTSTEP_TURSO_TOKEN": "tok-secret"},
            ):
                init_db(DB_PATH)
                seed_rates_if_empty(DB_PATH)
                cold_start_http_calls = len(sim.calls)
                self.assertLessEqual(cold_start_http_calls, 8)
                rates = get_all_rates(db_path=DB_PATH)
                self.assertEqual(len(rates), 72)
                # Warm cache skips redundant seed_rates & rate_snapshots queries
                rates2 = get_all_rates(tier="PSU", db_path=DB_PATH)
                self.assertGreater(len(rates2), 0)
                self.assertEqual(len(sim.calls), cold_start_http_calls + 2)

                # Verify get_session_bundle executes in a single batched Turso query inside scope
                sid = "22222222-2222-4222-8222-222222222222"
                ensure_session(sid, db_path=DB_PATH)
                before_bundle = len(sim.calls)
                with connection_scope(DB_PATH):
                    bundle = get_session_bundle(sid, db_path=DB_PATH)
                self.assertEqual(bundle["owner_key"], f"sess:{sid}")
                # 1 HTTP for 8 batched SELECTs + 1 HTTP for close
                self.assertLessEqual(len(sim.calls) - before_bundle, 2)

                # Verify plan lookup + save runs in minimal roundtrips inside connection_scope
                before_plan = len(sim.calls)
                with connection_scope(DB_PATH):
                    owner_k, prefs = get_preferences_with_owner(sid, db_path=DB_PATH)
                    req_id, strat_id = save_plan_interaction(
                        sid, "lump_sum", "", {"corpus_inr": 500000}, "HOLD_NEUTRAL", {"ok": True}, db_path=DB_PATH, owner_key=owner_k
                    )
                    self.assertGreater(req_id, 0)
                    self.assertGreater(strat_id, 0)
                    self.assertTrue(prefs["safety_first"])
                self.assertLessEqual(len(sim.calls) - before_plan, 3)

                # Verify connection_scope reuses one Turso baton across reads & transactional writes
                before_scope = len(sim.calls)
                with connection_scope(DB_PATH):
                    stats = get_session_public_stats(DB_PATH)
                    self.assertFalse(stats["has_admin"])
                    self.assertEqual(count_admin_users(db_path=DB_PATH), 0)
                self.assertLessEqual(len(sim.calls) - before_scope, 3)

                self.assertEqual(count_admin_users(db_path=DB_PATH), 0)
                u1, err = create_user_with_bootstrap(
                    "turso_admin",
                    "Turso Admin",
                    "SUPERADMIN",
                    "hash",
                    invite_ok=False,
                    email="turso@example.com",
                    phone="+919876543210",
                    notify_channel="ALL",
                    db_path=DB_PATH,
                )
                self.assertIsNone(err)
                self.assertEqual(u1["username"], "turso_admin")
                self.assertEqual(u1["notify_channel"], "ALL")

                # Duplicate username raises real sqlite3.IntegrityError through Hrana mapping
                with self.assertRaises(sqlite3.IntegrityError):
                    create_user_with_bootstrap(
                        "turso_admin", "Dup", "USER", "hash", invite_ok=False, db_path=DB_PATH
                    )

                # Verify baton & auth headers used across calls
                self.assertTrue(any(c["auth"] == "Bearer tok-secret" for c in sim.calls))
                self.assertTrue(any(c["body"].get("baton") == "baton-edge-1" for c in sim.calls))

                # Positional row access check on TursoRow
                with get_connection(DB_PATH) as conn:
                    row = conn.execute("SELECT username, role FROM users WHERE id = ?", (u1["id"],)).fetchone()
                    self.assertEqual(row[0], "turso_admin")
                    self.assertEqual(row["role"], "SUPERADMIN")


if __name__ == "__main__":
    unittest.main()
