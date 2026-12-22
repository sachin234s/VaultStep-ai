
"""SQLite persistence layer with parameterized queries."""

from __future__ import annotations

import contextvars
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from app.config import DB_PATH, TURSO_TOKEN, TURSO_URL
from app.turso_client import TursoConnection

_SCOPED_TURSO_VAR: contextvars.ContextVar[tuple[str, TursoConnection] | None] = contextvars.ContextVar(
    "vaultstep_scoped_turso", default=None
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_turso_active(db_path: Path = DB_PATH) -> bool:
    """Use Turso HTTP persistence only when configured and targeting the primary application DB_PATH."""
    url = os.environ.get("VAULTSTEP_TURSO_URL", "").strip() or TURSO_URL
    token = os.environ.get("VAULTSTEP_TURSO_TOKEN", "").strip() or TURSO_TOKEN
    return bool(url and token and Path(db_path) == DB_PATH)


@contextmanager
def connection_scope(db_path: Path = DB_PATH) -> Iterator[None]:
    """Share one Turso pipeline connection/baton across all DB calls within an HTTP request."""
    if not is_turso_active(db_path) or _SCOPED_TURSO_VAR.get() is not None:
        yield
        return
    url = os.environ.get("VAULTSTEP_TURSO_URL", "").strip() or TURSO_URL
    token = os.environ.get("VAULTSTEP_TURSO_TOKEN", "").strip() or TURSO_TOKEN
    conn = TursoConnection(url, token)
    conn.execute("PRAGMA foreign_keys=ON;")
    tok = _SCOPED_TURSO_VAR.set((str(db_path), conn))
    try:
        yield
        conn.commit_and_close()
    except Exception:
        conn.rollback()
        conn.close()
        raise
    finally:
        _SCOPED_TURSO_VAR.reset(tok)


def _execute_batch(
    conn: Any,
    statements: list[tuple[str, tuple[Any, ...] | list[Any]]],
    close: bool = False,
) -> list[Any]:
    """Execute multiple SQL statements in one network roundtrip on Turso, or sequentially on sqlite3."""
    if hasattr(conn, "execute_batch"):
        return conn.execute_batch(statements, close=close)
    return [conn.execute(sql, params) for sql, params in statements]


@contextmanager
def get_connection(db_path: Path = DB_PATH) -> Iterator[Any]:
    if is_turso_active(db_path):
        scoped = _SCOPED_TURSO_VAR.get()
        if scoped is not None and scoped[0] == str(db_path):
            conn = scoped[1]
            try:
                yield conn
            except Exception:
                conn.rollback()
                raise
            return
        url = os.environ.get("VAULTSTEP_TURSO_URL", "").strip() or TURSO_URL
        token = os.environ.get("VAULTSTEP_TURSO_TOKEN", "").strip() or TURSO_TOKEN
        conn = TursoConnection(url, token)
        try:
            conn.execute("PRAGMA foreign_keys=ON;")
            yield conn
            conn.commit_and_close()
        except Exception:
            conn.rollback()
            conn.close()
            raise
        return

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


_INITIALIZED_TARGETS: set[tuple[str, bool, str]] = set()


def init_db(db_path: Path = DB_PATH) -> None:
    use_turso = is_turso_active(db_path)
    turso_url = (os.environ.get("VAULTSTEP_TURSO_URL", "").strip() or TURSO_URL) if use_turso else ""
    cache_key = (str(db_path), use_turso, turso_url)
    if cache_key in _INITIALIZED_TARGETS and (use_turso or db_path.exists()):
        return

    with get_connection(db_path) as conn:
        # Single fast probe checks whether all modern tables & columns already exist
        can_auto_close = hasattr(conn, "execute_batch") and _SCOPED_TURSO_VAR.get() is None
        probe_sql = """
            SELECT name, sql FROM sqlite_master
            WHERE type='table' AND name IN (
                'users', 'sessions', 'rate_alerts', 'user_deposits',
                'notification_outbox', 'rate_snapshots', 'learned_preferences', 'equity_holdings', 'admin_audit_log', 'email_verifications', 'admin_invites', 'oauth_flows'
            )
            """
        schema_rows = _execute_batch(conn, [(probe_sql, ())], close=False)[0].fetchall()
        schema_map = {str(r["name"]): str(r["sql"] or "") for r in schema_rows}
        already_modern = (
            len(schema_map) == 12
            and "notify_channel" in schema_map.get("users", "")
            and "is_senior" in schema_map.get("users", "")
            and "email_verified" in schema_map.get("users", "")
            and "google_sub" in schema_map.get("users", "")
            and "pending_user_id" in schema_map.get("sessions", "")
            and "reauth_at" in schema_map.get("sessions", "")
            and "user_id" in schema_map.get("sessions", "")
            and "owner_key" in schema_map.get("rate_alerts", "")
        )
        if already_modern:
            if can_auto_close:
                conn.commit_and_close()
            _INITIALIZED_TARGETS.add(cache_key)
            return

        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'USER',
                email TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                notify_channel TEXT NOT NULL DEFAULT 'IN_APP',
                password_hash TEXT NOT NULL,
                totp_secret TEXT NOT NULL DEFAULT '',
                mfa_enabled INTEGER NOT NULL DEFAULT 0,
                is_senior INTEGER NOT NULL DEFAULT 0,
                email_verified INTEGER NOT NULL DEFAULT 0,
                google_sub TEXT,
                status TEXT NOT NULL DEFAULT 'ACTIVE',
                consent_at TEXT,
                approved_at TEXT,
                approved_by INTEGER,
                language TEXT NOT NULL DEFAULT '',
                tax_slab INTEGER,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS oauth_flows (
                state_hash TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                nonce TEXT NOT NULL,
                verifier TEXT NOT NULL,
                fresh INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS email_verifications (
                user_id INTEGER PRIMARY KEY,
                email TEXT NOT NULL,
                code_hash TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS admin_invites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token_hash TEXT UNIQUE NOT NULL,
                email TEXT NOT NULL,
                created_by INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_at TEXT,
                used_by INTEGER,
                revoked_at TEXT
            );

            CREATE TABLE IF NOT EXISTS admin_audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                actor_user_id INTEGER NOT NULL,
                actor_username TEXT NOT NULL,
                actor_role TEXT NOT NULL,
                action TEXT NOT NULL,
                target TEXT NOT NULL DEFAULT '',
                detail TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notification_outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_key TEXT NOT NULL,
                user_id INTEGER,
                channel TEXT NOT NULL,
                recipient TEXT NOT NULL,
                event_type TEXT NOT NULL,
                subject TEXT NOT NULL,
                message_body TEXT NOT NULL,
                delivery_status TEXT NOT NULL,
                provider_note TEXT NOT NULL DEFAULT '',
                dedupe_key TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                user_id INTEGER,
                created_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                consent_analytics INTEGER NOT NULL DEFAULT 0,
                pending_user_id INTEGER,
                reauth_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS user_passkeys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                credential_id TEXT UNIQUE NOT NULL,
                public_key TEXT NOT NULL,
                sign_count INTEGER NOT NULL DEFAULT 0,
                label TEXT NOT NULL DEFAULT 'Passkey',
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS webauthn_challenges (
                session_id TEXT PRIMARY KEY,
                challenge TEXT NOT NULL,
                user_id INTEGER,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS learned_preferences (
                session_id TEXT PRIMARY KEY,
                owner_key TEXT NOT NULL DEFAULT '',
                preferred_bank_tiers TEXT NOT NULL,
                liquidity_weight REAL NOT NULL DEFAULT 0.5,
                safety_first INTEGER NOT NULL DEFAULT 1,
                split_rd_preference INTEGER NOT NULL DEFAULT 1,
                notes_summary TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS planner_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                owner_key TEXT NOT NULL DEFAULT '',
                mode TEXT NOT NULL,
                prompt_text TEXT NOT NULL DEFAULT '',
                input_payload TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS strategy_responses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id INTEGER NOT NULL,
                session_id TEXT NOT NULL,
                owner_key TEXT NOT NULL DEFAULT '',
                policy_stance TEXT NOT NULL,
                strategy_payload TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (request_id) REFERENCES planner_requests(id) ON DELETE CASCADE,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS user_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                owner_key TEXT NOT NULL DEFAULT '',
                strategy_id INTEGER,
                widget_area TEXT NOT NULL,
                rating TEXT NOT NULL,
                reason_tag TEXT NOT NULL DEFAULT '',
                comment TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS rate_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                bank_id TEXT NOT NULL,
                bank_name TEXT NOT NULL,
                tier TEXT NOT NULL,
                tenure_label TEXT NOT NULL,
                tenure_months INTEGER NOT NULL,
                fd_rate REAL NOT NULL,
                senior_fd_rate REAL NOT NULL,
                rd_rate REAL NOT NULL,
                senior_rd_rate REAL NOT NULL,
                is_special_tenure INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                UNIQUE(bank_id, tenure_months, tenure_label)
            );

            CREATE TABLE IF NOT EXISTS rate_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                owner_key TEXT NOT NULL DEFAULT '',
                bank_id TEXT NOT NULL,
                bank_name TEXT NOT NULL,
                direction TEXT NOT NULL,
                target_rate REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'ACTIVE',
                triggered_message TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                triggered_at TEXT,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS analytics_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                event_name TEXT NOT NULL,
                page_path TEXT NOT NULL,
                meta_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_deposits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_key TEXT NOT NULL,
                holder_name TEXT NOT NULL DEFAULT 'Self',
                holder_is_senior INTEGER NOT NULL DEFAULT 0,
                bank_id TEXT NOT NULL,
                bank_name TEXT NOT NULL,
                deposit_type TEXT NOT NULL,
                principal_or_monthly_inr REAL NOT NULL,
                interest_rate_pct REAL NOT NULL,
                start_date TEXT NOT NULL,
                maturity_date TEXT NOT NULL,
                auto_renew INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS equity_holdings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_key TEXT NOT NULL,
                symbol TEXT NOT NULL,
                company_name TEXT NOT NULL,
                sector TEXT NOT NULL DEFAULT 'Diversified',
                quantity REAL NOT NULL,
                avg_buy_price REAL NOT NULL,
                current_price REAL NOT NULL,
                buy_date TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_notify_dedupe ON notification_outbox(owner_key, dedupe_key) WHERE dedupe_key != '';
            CREATE INDEX IF NOT EXISTS idx_notify_owner ON notification_outbox(owner_key);
            CREATE INDEX IF NOT EXISTS idx_learned_preferences_owner_key ON learned_preferences(owner_key);
            CREATE INDEX IF NOT EXISTS idx_planner_requests_owner_key ON planner_requests(owner_key);
            CREATE INDEX IF NOT EXISTS idx_strategy_responses_owner_key ON strategy_responses(owner_key);
            CREATE INDEX IF NOT EXISTS idx_user_feedback_owner_key ON user_feedback(owner_key);
            CREATE INDEX IF NOT EXISTS idx_rate_alerts_owner_key ON rate_alerts(owner_key);
            CREATE INDEX IF NOT EXISTS idx_equity_holdings_owner_key ON equity_holdings(owner_key);
            """
        )
        # Only inspect legacy schemas when `users` or `rate_alerts` pre-existed without modern columns
        if "users" in schema_map and "notify_channel" not in schema_map["users"]:
            ucols = [r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
            if "email" not in ucols:
                conn.execute("ALTER TABLE users ADD COLUMN email TEXT NOT NULL DEFAULT '';")
            if "phone" not in ucols:
                conn.execute("ALTER TABLE users ADD COLUMN phone TEXT NOT NULL DEFAULT '';")
            if "notify_channel" not in ucols:
                conn.execute("ALTER TABLE users ADD COLUMN notify_channel TEXT NOT NULL DEFAULT 'IN_APP';")

        # RBAC step 2: "60+" is a profile flag, not a role. Idempotent.
        if "users" in schema_map:
            ucols2 = [r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
            if "is_senior" not in ucols2:
                conn.execute("ALTER TABLE users ADD COLUMN is_senior INTEGER NOT NULL DEFAULT 0;")
            if "email_verified" not in ucols2:
                conn.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0;")
        conn.execute("UPDATE users SET is_senior = 1, role = 'USER' WHERE role = 'SENIOR'")

        # Google sign-in (auth redesign): new identity/status/profile columns. Idempotent.
        if "users" in schema_map:
            ucols3 = [r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
            retire_legacy = "status" not in ucols3
            for col, ddl in (
                ("google_sub", "TEXT"),
                ("status", "TEXT NOT NULL DEFAULT 'ACTIVE'"),
                ("consent_at", "TEXT"),
                ("approved_at", "TEXT"),
                ("approved_by", "INTEGER"),
                ("language", "TEXT NOT NULL DEFAULT ''"),
                ("tax_slab", "INTEGER"),
            ):
                if col not in ucols3:
                    conn.execute(f"ALTER TABLE users ADD COLUMN {col} {ddl};")
            if retire_legacy:
                # every pre-existing account is a password account: retired, data kept until a SuperAdmin purges it
                conn.execute("UPDATE users SET status = 'RETIRED'")
        if "sessions" in schema_map:
            scols = [r["name"] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()]
            if "pending_user_id" not in scols:
                conn.execute("ALTER TABLE sessions ADD COLUMN pending_user_id INTEGER;")
            if "reauth_at" not in scols:
                conn.execute("ALTER TABLE sessions ADD COLUMN reauth_at TEXT;")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub) WHERE google_sub IS NOT NULL")

        if "sessions" in schema_map and "user_id" not in schema_map["sessions"]:
            cols = [r["name"] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()]
            if "user_id" not in cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN user_id INTEGER;")

        if "rate_alerts" in schema_map and "owner_key" not in schema_map["rate_alerts"]:
            for tbl in ("learned_preferences", "planner_requests", "strategy_responses", "user_feedback", "rate_alerts"):
                tcols = [r["name"] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()]
                if "owner_key" not in tcols:
                    conn.execute(f"ALTER TABLE {tbl} ADD COLUMN owner_key TEXT NOT NULL DEFAULT '';")
                conn.execute(
                    f"""
                    UPDATE {tbl}
                    SET owner_key = COALESCE(
                        (SELECT 'user:' || s.user_id FROM sessions s WHERE s.session_id = {tbl}.session_id AND s.user_id IS NOT NULL),
                        'sess:' || session_id
                    )
                    WHERE owner_key = ''
                    """
                )
        _INITIALIZED_TARGETS.add(cache_key)


def _owner_key_in_conn(conn: sqlite3.Connection, session_id: str) -> str:
    row = conn.execute("SELECT user_id FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
    if row and row["user_id"]:
        return f"user:{int(row['user_id'])}"
    return f"sess:{session_id}"


def _refresh_session_activity(conn, row, now: str) -> None:
    """Any request from a signed-in browser counts as activity; a real idle gap signs it out."""
    import os
    try:
        last = datetime.fromisoformat(str(row["last_seen_at"] or now).replace("Z", "+00:00"))
        gap = (datetime.fromisoformat(now.replace("Z", "+00:00")) - last).total_seconds()
    except ValueError:
        gap = 0
    idle_limit = max(60, int(os.environ.get("VAULTSTEP_IDLE_TIMEOUT_SECONDS", "900")))
    if row["user_id"] and gap > idle_limit:
        conn.execute("UPDATE sessions SET user_id = NULL, last_seen_at = ? WHERE session_id = ?", (now, row["session_id"]))
    elif gap >= 60:
        conn.execute("UPDATE sessions SET last_seen_at = ? WHERE session_id = ?", (now, row["session_id"]))


def ensure_session(session_id: str, db_path: Path = DB_PATH) -> dict[str, Any]:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
        if row is None:
            _execute_batch(
                conn,
                [
                    (
                        "INSERT OR IGNORE INTO sessions (session_id, created_at, last_seen_at, consent_analytics) VALUES (?, ?, ?, 0)",
                        (session_id, now, now),
                    ),
                    (
                        """
                        INSERT OR IGNORE INTO learned_preferences
                        (session_id, owner_key, preferred_bank_tiers, liquidity_weight, safety_first, split_rd_preference, notes_summary, updated_at)
                        VALUES (?, ?, ?, 0.5, 1, 1, ?, ?)
                        """,
                        (session_id, f"sess:{session_id}", json.dumps(["PSU", "PRIVATE", "SFB"]), "Default balanced Indian saver profile", now),
                    ),
                ],
            )
            return {
                "session_id": session_id,
                "user_id": None,
                "created_at": now,
                "last_seen_at": now,
                "consent_analytics": 0,
            }
        _refresh_session_activity(conn, row, now)
        return dict(row)


def set_analytics_consent(session_id: str, consent: bool, db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE sessions SET consent_analytics = ? WHERE session_id = ?",
            (1 if consent else 0, session_id),
        )


def get_preferences_with_owner(session_id: str, db_path: Path = DB_PATH) -> tuple[str, dict[str, Any]]:
    """Resolve owner_key and learned preferences in minimal roundtrips."""
    with get_connection(db_path) as conn:
        row, owner_row = _execute_batch(
            conn,
            [
                (
                    """
                    SELECT lp.*
                    FROM learned_preferences lp
                    WHERE lp.owner_key = COALESCE(
                        (SELECT 'user:' || s.user_id FROM sessions s WHERE s.session_id = ? AND s.user_id IS NOT NULL),
                        'sess:' || ?
                    ) OR lp.session_id = ?
                    ORDER BY lp.updated_at DESC
                    LIMIT 1
                    """,
                    (session_id, session_id, session_id),
                ),
                ("SELECT user_id FROM sessions WHERE session_id = ?", (session_id,)),
            ],
        )
        pref_row = row.fetchone()
        sess_row = owner_row.fetchone()
        owner_key = f"user:{int(sess_row['user_id'])}" if (sess_row and sess_row["user_id"]) else f"sess:{session_id}"
        if not pref_row:
            return owner_key, {
                "preferred_bank_tiers": ["PSU", "PRIVATE", "SFB"],
                "liquidity_weight": 0.5,
                "safety_first": True,
                "split_rd_preference": True,
                "notes_summary": "Default balanced Indian saver profile",
            }
        data = dict(pref_row)
        data["preferred_bank_tiers"] = json.loads(data["preferred_bank_tiers"])
        data["safety_first"] = bool(data["safety_first"])
        data["split_rd_preference"] = bool(data["split_rd_preference"])
        return owner_key, data


def get_preferences(session_id: str, db_path: Path = DB_PATH) -> dict[str, Any]:
    _, prefs = get_preferences_with_owner(session_id, db_path=db_path)
    return prefs


def update_preferences(session_id: str, prefs: dict[str, Any], db_path: Path = DB_PATH) -> None:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        owner_key = _owner_key_in_conn(conn, session_id)
        cur = conn.execute(
            """
            UPDATE learned_preferences
            SET preferred_bank_tiers = ?, liquidity_weight = ?, safety_first = ?,
                split_rd_preference = ?, notes_summary = ?, updated_at = ?, owner_key = ?
            WHERE owner_key = ? OR session_id = ?
            """,
            (
                json.dumps(prefs["preferred_bank_tiers"]),
                float(prefs["liquidity_weight"]),
                1 if prefs["safety_first"] else 0,
                1 if prefs["split_rd_preference"] else 0,
                prefs["notes_summary"],
                now,
                owner_key,
                owner_key,
                session_id,
            ),
        )
        if cur.rowcount == 0:
            conn.execute(
                """
                INSERT INTO learned_preferences
                (session_id, owner_key, preferred_bank_tiers, liquidity_weight, safety_first, split_rd_preference, notes_summary, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    owner_key,
                    json.dumps(prefs["preferred_bank_tiers"]),
                    float(prefs["liquidity_weight"]),
                    1 if prefs["safety_first"] else 0,
                    1 if prefs["split_rd_preference"] else 0,
                    prefs["notes_summary"],
                    now,
                ),
            )


def save_plan_interaction(
    session_id: str,
    mode: str,
    prompt_text: str,
    input_payload: dict[str, Any],
    policy_stance: str,
    strategy_payload: dict[str, Any],
    db_path: Path = DB_PATH,
    owner_key: str | None = None,
) -> tuple[int, int]:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        resolved_owner = owner_key or _owner_key_in_conn(conn, session_id)
        cur1, cur2 = _execute_batch(
            conn,
            [
                (
                    """
                    INSERT INTO planner_requests (session_id, owner_key, mode, prompt_text, input_payload, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (session_id, resolved_owner, mode, prompt_text, json.dumps(input_payload), now),
                ),
                (
                    """
                    INSERT INTO strategy_responses (request_id, session_id, owner_key, policy_stance, strategy_payload, created_at)
                    VALUES (last_insert_rowid(), ?, ?, ?, ?, ?)
                    """,
                    (session_id, resolved_owner, policy_stance, json.dumps(strategy_payload), now),
                ),
            ],
        )
        return int(cur1.lastrowid), int(cur2.lastrowid)


def get_session_history(session_id: str, limit: int = 10, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        owner_key = _owner_key_in_conn(conn, session_id)
        rows = conn.execute(
            """
            SELECT r.id AS request_id, r.mode, r.prompt_text, r.input_payload, r.created_at,
                   s.id AS strategy_id, s.policy_stance, s.strategy_payload
            FROM planner_requests r
            JOIN strategy_responses s ON s.request_id = r.id
            WHERE r.owner_key = ? OR (r.owner_key = '' AND r.session_id = ?)
            ORDER BY r.id DESC
            LIMIT ?
            """,
            (owner_key, session_id, limit),
        ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["input_payload"] = json.loads(item["input_payload"])
            item["strategy_payload"] = json.loads(item["strategy_payload"])
            items.append(item)
        return items


def save_feedback(
    session_id: str,
    strategy_id: int | None,
    widget_area: str,
    rating: str,
    reason_tag: str,
    comment: str,
    db_path: Path = DB_PATH,
) -> int:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        owner_key = _owner_key_in_conn(conn, session_id)
        if strategy_id is not None and not conn.execute(
            "SELECT 1 FROM strategy_responses WHERE id = ? AND owner_key = ?", (strategy_id, owner_key)
        ).fetchone():
            strategy_id = None  # feedback can only point at your own plan
        cur = conn.execute(
            """
            INSERT INTO user_feedback (session_id, owner_key, strategy_id, widget_area, rating, reason_tag, comment, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, owner_key, strategy_id, widget_area, rating, reason_tag, comment, now),
        )
        return int(cur.lastrowid)


def get_session_feedback(session_id: str, limit: int = 10, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        owner_key = _owner_key_in_conn(conn, session_id)
        rows = conn.execute(
            """
            SELECT id, strategy_id, widget_area, rating, reason_tag, comment, created_at
            FROM user_feedback
            WHERE owner_key = ? OR (owner_key = '' AND session_id = ?)
            ORDER BY id DESC
            LIMIT ?
            """,
            (owner_key, session_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def get_global_feedback_stats(db_path: Path = DB_PATH) -> dict[str, Any]:
    with get_connection(db_path) as conn:
        total = conn.execute("SELECT COUNT(*) AS c FROM user_feedback").fetchone()["c"]
        helpful = conn.execute(
            "SELECT COUNT(*) AS c FROM user_feedback WHERE rating = 'helpful'"
        ).fetchone()["c"]
        tags = conn.execute(
            """
            SELECT reason_tag, COUNT(*) AS cnt
            FROM user_feedback
            WHERE reason_tag != ''
            GROUP BY reason_tag
            ORDER BY cnt DESC
            LIMIT 5
            """
        ).fetchall()
        return {
            "total_feedback": total,
            "helpful_count": helpful,
            "top_adjustment_tags": [dict(t) for t in tags],
        }


def save_rate_alert(
    session_id: str,
    bank_id: str,
    bank_name: str,
    direction: str,
    target_rate: float,
    db_path: Path = DB_PATH,
) -> int:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        owner_key = _owner_key_in_conn(conn, session_id)
        cur = conn.execute(
            """
            INSERT INTO rate_alerts (session_id, owner_key, bank_id, bank_name, direction, target_rate, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'ACTIVE', ?)
            """,
            (session_id, owner_key, bank_id, bank_name, direction, target_rate, now),
        )
        return int(cur.lastrowid)


def get_rate_alerts(session_id: str, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        owner_key = _owner_key_in_conn(conn, session_id)
        rows = conn.execute(
            """
            SELECT id, bank_id, bank_name, direction, target_rate, status, triggered_message, created_at, triggered_at
            FROM rate_alerts
            WHERE owner_key = ? OR (owner_key = '' AND session_id = ?)
            ORDER BY id DESC
            """,
            (owner_key, session_id),
        ).fetchall()
        return [dict(r) for r in rows]


def log_analytics_event(
    session_id: str,
    event_name: str,
    page_path: str,
    meta: dict[str, Any] | None = None,
    db_path: Path = DB_PATH,
) -> bool:
    """Record analytics only when the user consented."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT consent_analytics FROM sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
        if not row or not row["consent_analytics"]:
            return False
        conn.execute(
            """
            INSERT INTO analytics_events (session_id, event_name, page_path, meta_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, event_name, page_path, json.dumps(meta or {}), utc_now_iso()),
        )
        return True


def reset_session_data(session_id: str, db_path: Path = DB_PATH) -> None:
    """DPDP Act 2023 user data erasure for current session or user workspace."""
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        owner_key = _owner_key_in_conn(conn, session_id)
        if owner_key.startswith("user:"):
            stmts: list[tuple[str, tuple[Any, ...]]] = [
                (f"DELETE FROM {tbl} WHERE owner_key = ?", (owner_key,))
                for tbl in ("notification_outbox", "rate_alerts", "user_feedback", "strategy_responses", "planner_requests", "user_deposits", "equity_holdings")
            ]
            stmts.append(
                (
                    """
                    UPDATE learned_preferences
                    SET preferred_bank_tiers = ?, liquidity_weight = 0.5, safety_first = 1,
                        split_rd_preference = 1, notes_summary = ?, updated_at = ?
                    WHERE owner_key = ? OR session_id = ?
                    """,
                    (json.dumps(["PSU", "PRIVATE", "SFB"]), "Default balanced Indian saver profile", now, owner_key, session_id),
                )
            )
            _execute_batch(conn, stmts)
            return
        _execute_batch(
            conn,
            [
                ("DELETE FROM user_deposits WHERE owner_key = ?", (f"sess:{session_id}",)),
                ("DELETE FROM equity_holdings WHERE owner_key = ?", (f"sess:{session_id}",)),
                ("DELETE FROM sessions WHERE session_id = ?", (session_id,)),
                (
                    "INSERT OR IGNORE INTO sessions (session_id, created_at, last_seen_at, consent_analytics) VALUES (?, ?, ?, 0)",
                    (session_id, now, now),
                ),
                (
                    """
                    INSERT OR IGNORE INTO learned_preferences
                    (session_id, owner_key, preferred_bank_tiers, liquidity_weight, safety_first, split_rd_preference, notes_summary, updated_at)
                    VALUES (?, ?, ?, 0.5, 1, 1, ?, ?)
                    """,
                    (session_id, f"sess:{session_id}", json.dumps(["PSU", "PRIVATE", "SFB"]), "Default balanced Indian saver profile", now),
                ),
            ],
        )


def get_admin_and_superadmin_counts(db_path: Path = DB_PATH) -> tuple[int, int]:
    """Fetch ADMIN+SUPERADMIN count and SUPERADMIN count in one SQL query."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                SUM(CASE WHEN role IN ('ADMIN', 'SUPERADMIN') THEN 1 ELSE 0 END) AS admin_cnt,
                SUM(CASE WHEN role = 'SUPERADMIN' THEN 1 ELSE 0 END) AS super_cnt
            FROM users
            """
        ).fetchone()
        return int(row["admin_cnt"] or 0) if row else 0, int(row["super_cnt"] or 0) if row else 0


def count_admin_users(db_path: Path = DB_PATH) -> int:
    """Return the total count of existing ADMIN and SUPERADMIN accounts."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM users WHERE role IN ('ADMIN', 'SUPERADMIN')"
        ).fetchone()
        return int(row["c"]) if row else 0


def get_session_bundle(session_id: str, db_path: Path = DB_PATH) -> dict[str, Any]:
    """Fetch complete /api/session payload in a single database pipeline roundtrip."""
    now = utc_now_iso()
    owner_expr = "COALESCE((SELECT 'user:' || s.user_id FROM sessions s WHERE s.session_id = ? AND s.user_id IS NOT NULL), 'sess:' || ?)"
    with get_connection(db_path) as conn:
        cursors = _execute_batch(
            conn,
            [
                (
                    """
                    SELECT s.session_id, s.user_id, s.created_at, s.last_seen_at, s.consent_analytics,
                           u.id AS u_id, u.username, u.display_name, u.role, u.email, u.phone, u.notify_channel, u.is_senior, u.email_verified, u.created_at AS u_created_at
                    FROM sessions s
                    LEFT JOIN users u ON u.id = s.user_id
                    WHERE s.session_id = ?
                    """,
                    (session_id,),
                ),
                (
                    """
                    SELECT
                        (SELECT COUNT(*) FROM users WHERE role IN ('ADMIN', 'SUPERADMIN')) AS admin_cnt,
                        (SELECT COUNT(*) FROM users WHERE role = 'SUPERADMIN') AS super_cnt,
                        (SELECT COUNT(*) FROM user_feedback) AS total_fb,
                        (SELECT COALESCE(SUM(CASE WHEN rating = 'helpful' THEN 1 ELSE 0 END), 0) FROM user_feedback) AS helpful_fb
                    """,
                    (),
                ),
                (
                    f"""
                    SELECT * FROM learned_preferences
                    WHERE owner_key = {owner_expr} OR session_id = ?
                    ORDER BY updated_at DESC LIMIT 1
                    """,
                    (session_id, session_id, session_id),
                ),
                (
                    f"""
                    SELECT r.id AS request_id, r.mode, r.prompt_text, r.input_payload, r.created_at,
                           s.id AS strategy_id, s.policy_stance, s.strategy_payload
                    FROM planner_requests r
                    JOIN strategy_responses s ON s.request_id = r.id
                    WHERE r.owner_key = {owner_expr} OR (r.owner_key = '' AND r.session_id = ?)
                    ORDER BY r.id DESC
                    LIMIT 8
                    """,
                    (session_id, session_id, session_id),
                ),
                (
                    f"""
                    SELECT id, bank_id, bank_name, direction, target_rate, status, triggered_message, created_at, triggered_at
                    FROM rate_alerts
                    WHERE owner_key = {owner_expr} OR (owner_key = '' AND session_id = ?)
                    ORDER BY id DESC
                    """,
                    (session_id, session_id, session_id),
                ),
                (
                    f"""
                    SELECT id, strategy_id, widget_area, rating, reason_tag, comment, created_at
                    FROM user_feedback
                    WHERE owner_key = {owner_expr} OR (owner_key = '' AND session_id = ?)
                    ORDER BY id DESC
                    LIMIT 8
                    """,
                    (session_id, session_id, session_id),
                ),
                (
                    f"""
                    SELECT * FROM user_deposits
                    WHERE owner_key = {owner_expr}
                    ORDER BY maturity_date ASC, id DESC
                    """,
                    (session_id, session_id),
                ),
                (
                    f"""
                    SELECT id, channel, recipient, event_type, subject, message_body, delivery_status, provider_note, created_at,
                           COUNT(*) OVER() AS _total_count
                    FROM notification_outbox
                    WHERE owner_key = {owner_expr}
                    ORDER BY id DESC
                    LIMIT 8
                    """,
                    (session_id, session_id),
                ),
            ],
        )

        srow = cursors[0].fetchone()
        pub_row = cursors[1].fetchone()
        pref_row = cursors[2].fetchone()
        hist_rows = cursors[3].fetchall()
        alert_rows = cursors[4].fetchall()
        fb_rows = cursors[5].fetchall()
        dep_rows = cursors[6].fetchall()
        notif_rows = cursors[7].fetchall()

        if srow is None:
            _execute_batch(
                conn,
                [
                    (
                        "INSERT OR IGNORE INTO sessions (session_id, created_at, last_seen_at, consent_analytics) VALUES (?, ?, ?, 0)",
                        (session_id, now, now),
                    ),
                    (
                        """
                        INSERT OR IGNORE INTO learned_preferences
                        (session_id, owner_key, preferred_bank_tiers, liquidity_weight, safety_first, split_rd_preference, notes_summary, updated_at)
                        VALUES (?, ?, ?, 0.5, 1, 1, ?, ?)
                        """,
                        (session_id, f"sess:{session_id}", json.dumps(["PSU", "PRIVATE", "SFB"]), "Default balanced Indian saver profile", now),
                    ),
                ],
            )
            current_user = None
            owner_key = f"sess:{session_id}"
            consent_analytics = False
        else:
            if str(srow["last_seen_at"] or "")[:13] != now[:13]:
                conn.execute("UPDATE sessions SET last_seen_at = ? WHERE session_id = ?", (now, session_id))
            consent_analytics = bool(srow["consent_analytics"])
            if srow["u_id"]:
                current_user = {
                    "id": int(srow["u_id"]),
                    "username": srow["username"],
                    "display_name": srow["display_name"],
                    "role": srow["role"],
                    "email": srow["email"],
                    "phone": srow["phone"],
                    "notify_channel": srow["notify_channel"],
                    "is_senior": int(srow["is_senior"] or 0),
                    "email_verified": int(srow["email_verified"] or 0),
                    "created_at": srow["u_created_at"],
                }
                owner_key = f"user:{int(srow['u_id'])}"
            else:
                current_user = None
                owner_key = f"sess:{session_id}"

        total_fb = int(pub_row["total_fb"] or 0) if pub_row else 0
        helpful_fb = int(pub_row["helpful_fb"] or 0) if pub_row else 0

        if pref_row:
            prefs = dict(pref_row)
            prefs["preferred_bank_tiers"] = json.loads(prefs["preferred_bank_tiers"])
            prefs["safety_first"] = bool(prefs["safety_first"])
            prefs["split_rd_preference"] = bool(prefs["split_rd_preference"])
        else:
            prefs = {
                "preferred_bank_tiers": ["PSU", "PRIVATE", "SFB"],
                "liquidity_weight": 0.5,
                "safety_first": True,
                "split_rd_preference": True,
                "notes_summary": "Default balanced Indian saver profile",
            }

        history = []
        for hr in hist_rows:
            item = dict(hr)
            item["input_payload"] = json.loads(item["input_payload"])
            item["strategy_payload"] = json.loads(item["strategy_payload"])
            history.append(item)

        deposits = []
        for dr in dep_rows:
            d = dict(dr)
            d["holder_is_senior"] = bool(d["holder_is_senior"])
            d["auto_renew"] = bool(d["auto_renew"])
            deposits.append(d)

        notif_total = int(notif_rows[0]["_total_count"]) if notif_rows else 0
        notifications = [{k: v for k, v in dict(nr).items() if k != "_total_count"} for nr in notif_rows]
        notif_pg = {
            "page": 1,
            "page_size": 8,
            "total": notif_total,
            "total_pages": max(1, (notif_total + 7) // 8),
            "has_prev": False,
            "has_next": notif_total > 8,
        }

        return {
            "owner_key": owner_key,
            "current_user": current_user,
            "consent_analytics": consent_analytics,
            "has_admin": bool(pub_row and int(pub_row["admin_cnt"] or 0) > 0),
            "has_superadmin": bool(pub_row and int(pub_row["super_cnt"] or 0) > 0),
            "global_feedback_stats": {
                "total_feedback": total_fb,
                "helpful_count": helpful_fb,
                "helpful_pct": round((helpful_fb / total_fb) * 100.0, 1) if total_fb else 0.0,
            },
            "preferences": prefs,
            "history": history,
            "alerts": [dict(r) for r in alert_rows],
            "feedback_history": [dict(r) for r in fb_rows],
            "deposits": deposits,
            "notifications": notifications,
            "notifications_pagination": notif_pg,
        }


def get_session_public_stats(db_path: Path = DB_PATH) -> dict[str, Any]:
    """Fetch admin existence flags and feedback summary in a single SQL query."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM users WHERE role IN ('ADMIN', 'SUPERADMIN')) AS admin_cnt,
                (SELECT COUNT(*) FROM users WHERE role = 'SUPERADMIN') AS super_cnt,
                (SELECT COUNT(*) FROM user_feedback) AS total_fb,
                (SELECT COALESCE(SUM(CASE WHEN rating = 'helpful' THEN 1 ELSE 0 END), 0) FROM user_feedback) AS helpful_fb
            """
        ).fetchone()
        total = int(row["total_fb"] or 0) if row else 0
        helpful = int(row["helpful_fb"] or 0) if row else 0
        return {
            "has_admin": bool(row and int(row["admin_cnt"] or 0) > 0),
            "has_superadmin": bool(row and int(row["super_cnt"] or 0) > 0),
            "global_feedback_stats": {
                "total_feedback": total,
                "helpful_count": helpful,
                "helpful_pct": round((helpful / total) * 100.0, 1) if total else 0.0,
            },
        }


def create_user_with_bootstrap(
    username: str,
    display_name: str,
    role: str,
    password_hash: str,
    invite_ok: bool,
    email: str = "",
    phone: str = "",
    notify_channel: str = "IN_APP",
    is_senior: bool = False,
    db_path: Path = DB_PATH,
) -> tuple[dict[str, Any] | None, str | None]:
    """Atomically register a user, allowing first ADMIN/SUPERADMIN creation without invite code."""
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        admin_count = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM users WHERE role IN ('ADMIN', 'SUPERADMIN')"
            ).fetchone()["c"]
        )
        super_count = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM users WHERE role = 'SUPERADMIN'"
            ).fetchone()["c"]
        )
        if admin_count > 0:
            if role == "SUPERADMIN":
                if super_count > 0:
                    return None, "A SuperAdmin already exists; please sign in or ask your SuperAdmin to promote you."
                if not invite_ok:
                    return None, "Enter a valid Admin Invite Code to claim the first SuperAdmin role."
            elif role == "ADMIN":
                return None, "Admin accounts are created by a SuperAdmin invite, not by registration."
        cur = conn.execute(
            """
            INSERT INTO users (username, display_name, role, email, phone, notify_channel, is_senior, password_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (username, display_name, role, email, phone, notify_channel, 1 if is_senior else 0, password_hash, now),
        )
        row = conn.execute(
            "SELECT id, username, display_name, role, email, phone, notify_channel, is_senior, email_verified, created_at FROM users WHERE id = ?",
            (int(cur.lastrowid),),
        ).fetchone()
        return dict(row), None


def create_user(
    username: str,
    display_name: str,
    role: str,
    password_hash: str,
    email: str = "",
    phone: str = "",
    notify_channel: str = "IN_APP",
    is_senior: bool = False,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO users (username, display_name, role, email, phone, notify_channel, is_senior, password_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (username, display_name, role, email, phone, notify_channel, 1 if is_senior else 0, password_hash, now),
        )
        row = conn.execute(
            "SELECT id, username, display_name, role, email, phone, notify_channel, is_senior, email_verified, created_at FROM users WHERE id = ?",
            (int(cur.lastrowid),),
        ).fetchone()
        return dict(row)


def get_user_by_username(username: str, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        return dict(row) if row else None


def get_user_by_id(user_id: int, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, username, display_name, role, email, phone, notify_channel, is_senior, email_verified, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


def update_user_senior_flag(user_id: int, is_senior: bool, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    """Profile preference only: it pre-ticks the 60+ toggle in the planner; it grants no permission."""
    with get_connection(db_path) as conn:
        conn.execute("UPDATE users SET is_senior = ? WHERE id = ?", (1 if is_senior else 0, user_id))
        row = conn.execute(
            "SELECT id, username, display_name, role, email, phone, notify_channel, is_senior, email_verified, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


def update_user_notification_settings(
    user_id: int,
    email: str,
    phone: str,
    notify_channel: str,
    db_path: Path = DB_PATH,
) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE users SET email = ?, phone = ?, notify_channel = ?, "
            "email_verified = CASE WHEN lower(email) = lower(?) THEN email_verified ELSE 0 END WHERE id = ?",
            (email, phone, notify_channel, email, user_id),
        )
        row = conn.execute(
            "SELECT id, username, display_name, role, email, phone, notify_channel, is_senior, email_verified, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


def has_notification_dedupe(owner_key: str, dedupe_key: str, db_path: Path = DB_PATH) -> bool:
    if not dedupe_key:
        return False
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT 1 FROM notification_outbox WHERE owner_key = ? AND dedupe_key = ? LIMIT 1",
            (owner_key, dedupe_key),
        ).fetchone()
        return row is not None


def filter_existing_notification_dedupes(
    owner_key: str, dedupe_keys: list[str], db_path: Path = DB_PATH
) -> set[str]:
    """Return subset of dedupe_keys already persisted for owner_key in a single SQL query."""
    keys = [k for k in dedupe_keys if k]
    if not keys:
        return set()
    placeholders = ", ".join("?" for _ in keys)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"SELECT dedupe_key FROM notification_outbox WHERE owner_key = ? AND dedupe_key IN ({placeholders})",
            (owner_key, *keys),
        ).fetchall()
        return {str(r["dedupe_key"]) for r in rows}


def log_notification_outbox(
    owner_key: str,
    user_id: int | None,
    channel: str,
    recipient: str,
    event_type: str,
    subject: str,
    message_body: str,
    delivery_status: str,
    provider_note: str = "",
    dedupe_key: str = "",
    db_path: Path = DB_PATH,
) -> int | None:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO notification_outbox
            (owner_key, user_id, channel, recipient, event_type, subject, message_body, delivery_status, provider_note, dedupe_key, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (owner_key, user_id, channel, recipient, event_type, subject, message_body, delivery_status, provider_note, dedupe_key, now),
        )
        return int(cur.lastrowid) if cur.rowcount > 0 else None


def paginate_list(items: list[Any], page: int = 1, page_size: int = 12) -> tuple[list[Any], dict[str, Any]]:
    """Slice any ordered list consistently and return standard pagination metadata."""
    total = len(items)
    size = max(1, min(100, int(page_size)))
    total_pages = max(1, (total + size - 1) // size)
    curr = max(1, min(total_pages, int(page)))
    start = (curr - 1) * size
    return items[start : start + size], {
        "page": curr,
        "page_size": size,
        "total": total,
        "total_pages": total_pages,
        "has_prev": curr > 1,
        "has_next": curr < total_pages,
    }


def list_user_notifications(owner_key: str, limit: int = 25, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, channel, recipient, event_type, subject, message_body, delivery_status, provider_note, created_at
            FROM notification_outbox
            WHERE owner_key = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (owner_key, limit),
        ).fetchall()
        return [dict(r) for r in rows]


def list_user_notifications_paginated(
    owner_key: str, page: int = 1, page_size: int = 8, db_path: Path = DB_PATH
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    with get_connection(db_path) as conn:
        total = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM notification_outbox WHERE owner_key = ?", (owner_key,)
            ).fetchone()["c"]
        )
        size = max(1, min(50, int(page_size)))
        total_pages = max(1, (total + size - 1) // size)
        curr = max(1, min(total_pages, int(page)))
        offset = (curr - 1) * size
        rows = conn.execute(
            """
            SELECT id, channel, recipient, event_type, subject, message_body, delivery_status, provider_note, created_at
            FROM notification_outbox
            WHERE owner_key = ?
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            (owner_key, size, offset),
        ).fetchall()
        return [dict(r) for r in rows], {
            "page": curr,
            "page_size": size,
            "total": total,
            "total_pages": total_pages,
            "has_prev": curr > 1,
            "has_next": curr < total_pages,
        }


def attach_user_to_session(session_id: str, user_id: int, db_path: Path = DB_PATH) -> str:
    """Rotate session ID upon authentication and restore/migrate user-owned planner & portfolio data."""
    new_sid = str(uuid.uuid4())
    now = utc_now_iso()
    user_owner = f"user:{user_id}"
    guest_owner = f"sess:{session_id}"
    anchor_sid = f"owner-vault:{user_id}"
    with get_connection(db_path) as conn:
        c_old, c_ex, c_gp = _execute_batch(
            conn,
            [
                ("SELECT consent_analytics FROM sessions WHERE session_id = ?", (session_id,)),
                ("SELECT * FROM learned_preferences WHERE owner_key = ? ORDER BY updated_at DESC LIMIT 1", (user_owner,)),
                ("SELECT * FROM learned_preferences WHERE session_id = ?", (session_id,)),
            ],
        )
        old_row = c_old.fetchone()
        existing_pref = c_ex.fetchone()
        guest_pref = c_gp.fetchone()
        consent = old_row["consent_analytics"] if old_row else 0

        write_stmts: list[tuple[str, tuple[Any, ...]]] = [
            (
                "INSERT INTO sessions (session_id, user_id, created_at, last_seen_at, consent_analytics) VALUES (?, ?, ?, ?, ?)",
                (new_sid, user_id, now, now, consent),
            )
        ]

        # Preserve existing learned preferences if user already customized them; otherwise adopt guest prefs
        if existing_pref:
            if (
                guest_pref
                and existing_pref["notes_summary"] == "Default balanced Indian saver profile"
                and guest_pref["notes_summary"] != "Default balanced Indian saver profile"
            ):
                write_stmts.append(
                    (
                        """
                        UPDATE learned_preferences
                        SET session_id = ?, preferred_bank_tiers = ?, liquidity_weight = ?,
                            safety_first = ?, split_rd_preference = ?, notes_summary = ?, updated_at = ?
                        WHERE session_id = ?
                        """,
                        (
                            new_sid,
                            guest_pref["preferred_bank_tiers"],
                            guest_pref["liquidity_weight"],
                            guest_pref["safety_first"],
                            guest_pref["split_rd_preference"],
                            guest_pref["notes_summary"],
                            guest_pref["updated_at"],
                            existing_pref["session_id"],
                        ),
                    )
                )
            else:
                write_stmts.append(
                    ("UPDATE learned_preferences SET session_id = ? WHERE session_id = ?", (new_sid, existing_pref["session_id"]))
                )
            write_stmts.append(
                ("DELETE FROM learned_preferences WHERE owner_key = ? AND session_id != ?", (user_owner, new_sid))
            )
            write_stmts.append(("DELETE FROM learned_preferences WHERE session_id = ?", (session_id,)))
        elif guest_pref:
            write_stmts.append(
                ("UPDATE learned_preferences SET session_id = ?, owner_key = ? WHERE session_id = ?", (new_sid, user_owner, session_id))
            )
        else:
            write_stmts.append(
                (
                    """
                    INSERT INTO learned_preferences
                    (session_id, owner_key, preferred_bank_tiers, liquidity_weight, safety_first, split_rd_preference, notes_summary, updated_at)
                    VALUES (?, ?, ?, 0.5, 1, 1, ?, ?)
                    """,
                    (new_sid, user_owner, json.dumps(["PSU", "PRIVATE", "SFB"]), "Default balanced Indian saver profile", now),
                )
            )

        # Attach both returning user records and any guest-session records to rotated session
        for tbl in ("planner_requests", "strategy_responses", "user_feedback", "rate_alerts"):
            write_stmts.append(
                (
                    f"""
                    UPDATE {tbl}
                    SET session_id = ?, owner_key = ?
                    WHERE owner_key = ? OR session_id = ? OR owner_key = ?
                    """,
                    (new_sid, user_owner, user_owner, session_id, guest_owner),
                )
            )
        write_stmts.append(("UPDATE user_deposits SET owner_key = ? WHERE owner_key = ?", (user_owner, guest_owner)))
        write_stmts.append(("UPDATE equity_holdings SET owner_key = ? WHERE owner_key = ?", (user_owner, guest_owner)))
        write_stmts.append(("DELETE FROM sessions WHERE session_id IN (?, ?)", (session_id, anchor_sid)))
        _execute_batch(conn, write_stmts)
    return new_sid


def detach_user_from_session(session_id: str, db_path: Path = DB_PATH) -> str:
    """Sign out cleanly: park authenticated user data under owner-vault and issue a fresh guest session."""
    now = utc_now_iso()
    new_guest_sid = str(uuid.uuid4())
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT user_id, last_seen_at FROM sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
        stmts: list[tuple[str, tuple[Any, ...]]] = []
        if row and row["user_id"]:
            uid = int(row["user_id"])
            user_owner = f"user:{uid}"
            anchor_sid = f"owner-vault:{uid}"
            seen = row["last_seen_at"] or now
            stmts.append(
                (
                    """
                    INSERT INTO sessions (session_id, user_id, created_at, last_seen_at, consent_analytics)
                    VALUES (?, ?, ?, ?, 0)
                    ON CONFLICT(session_id) DO UPDATE SET user_id = excluded.user_id, last_seen_at = excluded.last_seen_at
                    """,
                    (anchor_sid, uid, now, seen),
                )
            )
            for tbl in ("learned_preferences", "planner_requests", "strategy_responses", "user_feedback", "rate_alerts"):
                stmts.append(
                    (
                        f"""
                        UPDATE {tbl}
                        SET session_id = ?, owner_key = ?
                        WHERE owner_key = ? OR session_id = ?
                        """,
                        (anchor_sid, user_owner, user_owner, session_id),
                    )
                )
            stmts.append(("DELETE FROM sessions WHERE session_id = ?", (session_id,)))
        else:
            stmts.append(("UPDATE sessions SET user_id = NULL WHERE session_id = ?", (session_id,)))
        stmts.extend(
            [
                (
                    "INSERT OR IGNORE INTO sessions (session_id, created_at, last_seen_at, consent_analytics) VALUES (?, ?, ?, 0)",
                    (new_guest_sid, now, now),
                ),
                (
                    """
                    INSERT OR IGNORE INTO learned_preferences
                    (session_id, owner_key, preferred_bank_tiers, liquidity_weight, safety_first, split_rd_preference, notes_summary, updated_at)
                    VALUES (?, ?, ?, 0.5, 1, 1, ?, ?)
                    """,
                    (new_guest_sid, f"sess:{new_guest_sid}", json.dumps(["PSU", "PRIVATE", "SFB"]), "Default balanced Indian saver profile", now),
                ),
            ]
        )
        _execute_batch(conn, stmts)
    return new_guest_sid


def resolve_owner_key(session_id: str, db_path: Path = DB_PATH) -> tuple[str, dict[str, Any] | None]:
    import os
    idle_limit = max(60, int(os.environ.get("VAULTSTEP_IDLE_TIMEOUT_SECONDS", "900")))
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT u.id, u.username, u.display_name, u.role, u.email, u.phone, u.notify_channel, u.is_senior, u.email_verified,
                   u.mfa_enabled, u.created_at, s.last_seen_at
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.session_id = ?
            """,
            (session_id,),
        ).fetchone()
        if row:
            data = dict(row)
            last_seen_raw = data.pop("last_seen_at", "")
            expired = False
            if last_seen_raw:
                try:
                    last_dt = datetime.fromisoformat(last_seen_raw.replace("Z", "+00:00"))
                    if (now_dt - last_dt).total_seconds() > idle_limit:
                        expired = True
                except ValueError:
                    pass
            if expired:
                conn.execute("UPDATE sessions SET user_id = NULL WHERE session_id = ?", (session_id,))
                return f"sess:{session_id}", None
            conn.execute("UPDATE sessions SET last_seen_at = ? WHERE session_id = ?", (now_iso, session_id))
            return f"user:{data['id']}", data
    return f"sess:{session_id}", None


def get_mfa_policy(db_path: Path = DB_PATH) -> str:
    try:
        with get_connection(db_path) as conn:
            row = conn.execute("SELECT value FROM app_settings WHERE key = 'mfa_policy'").fetchone()
        val = (row["value"] if row else "off").lower()
        return val if val in {"off", "optional", "required"} else "off"
    except Exception:
        return "off"


def set_mfa_policy(policy: str, db_path: Path = DB_PATH) -> str:
    clean = (policy or "off").strip().lower()
    if clean not in {"off", "optional", "required"}:
        raise ValueError("mfa_policy must be 'off', 'optional', or 'required'.")
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO app_settings (key, value, updated_at) VALUES ('mfa_policy', ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (clean, now),
        )
    return clean


def set_user_totp_secret(user_id: int, secret: str, db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute("UPDATE users SET totp_secret = ? WHERE id = ?", (secret, user_id))


def set_user_mfa_enabled(user_id: int, enabled: bool, db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute("UPDATE users SET mfa_enabled = ? WHERE id = ?", (1 if enabled else 0, user_id))


def save_webauthn_challenge(session_id: str, challenge: str, user_id: int | None = None, db_path: Path = DB_PATH) -> None:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO webauthn_challenges (session_id, challenge, user_id, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                challenge = excluded.challenge,
                user_id = excluded.user_id,
                created_at = excluded.created_at
            """,
            (session_id, challenge, user_id, now),
        )


def pop_webauthn_challenge(session_id: str, db_path: Path = DB_PATH) -> tuple[str, int | None] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT challenge, user_id FROM webauthn_challenges WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if not row:
            return None
        conn.execute("DELETE FROM webauthn_challenges WHERE session_id = ?", (session_id,))
        return str(row["challenge"]), (int(row["user_id"]) if row["user_id"] is not None else None)


def save_user_passkey(
    user_id: int,
    credential_id: str,
    public_key: str,
    sign_count: int = 0,
    label: str = "Passkey",
    db_path: Path = DB_PATH,
) -> None:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO user_passkeys (user_id, credential_id, public_key, sign_count, label, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, credential_id, public_key, int(sign_count), label or "Passkey", now),
        )


def get_user_passkeys(user_id: int, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, credential_id, public_key, sign_count, label, created_at FROM user_passkeys WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_passkey_by_credential_id(credential_id: str, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, user_id, credential_id, public_key, sign_count, label, created_at FROM user_passkeys WHERE credential_id = ?",
            (credential_id,),
        ).fetchone()
    return dict(row) if row else None


def update_passkey_sign_count(credential_id: str, sign_count: int, db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE user_passkeys SET sign_count = ? WHERE credential_id = ?",
            (int(sign_count), credential_id),
        )


def delete_user_passkey(user_id: int, passkey_id: int, db_path: Path = DB_PATH) -> bool:
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "DELETE FROM user_passkeys WHERE id = ? AND user_id = ?",
            (int(passkey_id), int(user_id)),
        )
        return cur.rowcount > 0


def get_user_mfa_state(user_id: int, db_path: Path = DB_PATH) -> dict[str, Any]:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, username, role, totp_secret, mfa_enabled FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    return dict(row) if row else {}


def add_user_deposit(
    owner_key: str,
    bank_name: str,
    deposit: dict[str, Any],
    db_path: Path = DB_PATH,
) -> int:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO user_deposits
            (owner_key, holder_name, holder_is_senior, bank_id, bank_name, deposit_type,
             principal_or_monthly_inr, interest_rate_pct, start_date, maturity_date, auto_renew, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                owner_key,
                deposit["holder_name"],
                1 if deposit["holder_is_senior"] else 0,
                deposit["bank_id"],
                bank_name,
                deposit["deposit_type"],
                deposit["principal_or_monthly_inr"],
                deposit["interest_rate_pct"],
                deposit["start_date"],
                deposit["maturity_date"],
                1 if deposit["auto_renew"] else 0,
                deposit.get("notes", ""),
                now,
            ),
        )
        return int(cur.lastrowid)


def add_user_deposits_bulk(
    owner_key: str,
    entries: list[tuple[str, dict[str, Any]]],
    db_path: Path = DB_PATH,
) -> None:
    """Insert multiple deposits in a single database pipeline roundtrip."""
    if not entries:
        return
    now = utc_now_iso()
    sql = """
        INSERT INTO user_deposits
        (owner_key, holder_name, holder_is_senior, bank_id, bank_name, deposit_type,
         principal_or_monthly_inr, interest_rate_pct, start_date, maturity_date, auto_renew, notes, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    stmts = [
        (
            sql,
            (
                owner_key,
                deposit["holder_name"],
                1 if deposit["holder_is_senior"] else 0,
                deposit["bank_id"],
                bank_name,
                deposit["deposit_type"],
                deposit["principal_or_monthly_inr"],
                deposit["interest_rate_pct"],
                deposit["start_date"],
                deposit["maturity_date"],
                1 if deposit["auto_renew"] else 0,
                deposit.get("notes", ""),
                now,
            ),
        )
        for bank_name, deposit in entries
    ]
    with get_connection(db_path) as conn:
        _execute_batch(conn, stmts)


def list_user_deposits(owner_key: str, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM user_deposits WHERE owner_key = ? ORDER BY maturity_date ASC, id DESC",
            (owner_key,),
        ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            d["holder_is_senior"] = bool(d["holder_is_senior"])
            d["auto_renew"] = bool(d["auto_renew"])
            items.append(d)
        return items


def delete_user_deposit(owner_key: str, deposit_id: int, db_path: Path = DB_PATH) -> bool:
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "DELETE FROM user_deposits WHERE id = ? AND owner_key = ?",
            (deposit_id, owner_key),
        )
        return cur.rowcount > 0


def replace_equity_holdings_bulk(
    owner_key: str,
    holdings: list[dict[str, Any]],
    db_path: Path = DB_PATH,
) -> int:
    """Replace saved equity holdings for owner_key atomically in one batched pipeline."""
    now = utc_now_iso()
    stmts: list[tuple[str, tuple[Any, ...]]] = [("DELETE FROM equity_holdings WHERE owner_key = ?", (owner_key,))]
    sql = """
        INSERT INTO equity_holdings
        (owner_key, symbol, company_name, sector, quantity, avg_buy_price, current_price, buy_date, notes, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    for h in holdings:
        stmts.append(
            (
                sql,
                (
                    owner_key,
                    str(h["symbol"])[:24],
                    str(h["company_name"])[:80],
                    str(h.get("sector", "Diversified"))[:40],
                    float(h["quantity"]),
                    float(h["avg_buy_price"]),
                    float(h["current_price"]),
                    str(h.get("buy_date", ""))[:12],
                    str(h.get("notes", ""))[:120],
                    now,
                ),
            )
        )
    with get_connection(db_path) as conn:
        _execute_batch(conn, stmts)
    return len(holdings)


def list_equity_holdings(owner_key: str, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM equity_holdings WHERE owner_key = ? ORDER BY (quantity * current_price) DESC, id ASC",
            (owner_key,),
        ).fetchall()
        return [dict(r) for r in rows]


def clear_equity_holdings(owner_key: str, db_path: Path = DB_PATH) -> int:
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM equity_holdings WHERE owner_key = ?", (owner_key,))
        return cur.rowcount


def admin_list_users(
    dormant_days: int = 30, page: int = 1, page_size: int = 10, db_path: Path = DB_PATH
) -> dict[str, Any]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=dormant_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with get_connection(db_path) as conn:
        c_rows, c_counts = _execute_batch(
            conn,
            [
                (
                    """
                    SELECT u.id, u.username, u.display_name, u.role, u.email, u.phone, u.notify_channel, u.created_at,
                           MAX(s.last_seen_at) AS last_seen_at,
                           (SELECT COUNT(*) FROM user_deposits d WHERE d.owner_key = 'user:' || u.id) AS deposit_count
                    FROM users u
                    LEFT JOIN sessions s ON s.user_id = u.id
                    GROUP BY u.id
                    ORDER BY u.id ASC
                    """,
                    (),
                ),
                (
                    """
                    SELECT
                        (SELECT COUNT(*) FROM sessions WHERE user_id IS NULL) AS guest_total,
                        (SELECT COUNT(*) FROM sessions s
                         WHERE s.user_id IS NULL
                           AND (s.last_seen_at < ? OR (
                             NOT EXISTS (SELECT 1 FROM planner_requests p WHERE p.session_id = s.session_id)
                             AND NOT EXISTS (SELECT 1 FROM user_deposits d WHERE d.owner_key = 'sess:' || s.session_id)
                           ))) AS dormant_guests
                    """,
                    (cutoff,),
                ),
            ],
        )
        rows = c_rows.fetchall()
        cnt_row = c_counts.fetchone()
        guest_total = int(cnt_row["guest_total"] or 0) if cnt_row else 0
        dormant_guests = int(cnt_row["dormant_guests"] or 0) if cnt_row else 0

        from app.security import mask_email, mask_phone

        users = []
        for r in rows:
            u = dict(r)
            last_seen = u["last_seen_at"]
            u["is_dormant"] = (last_seen is None) or (last_seen < cutoff)
            u["email"] = mask_email(u.get("email", ""))
            u["phone"] = mask_phone(u.get("phone", ""))
            users.append(u)
        paged_users, pagination = paginate_list(users, page=page, page_size=page_size)
        return {
            "users": paged_users,
            "total_users": len(users),
            "pagination": pagination,
            "guest_sessions_total": guest_total,
            "dormant_guest_sessions": dormant_guests,
        }


# ---------------------------------------------------------------------------
# Email verification and per-person admin invites (RBAC step 4)
# Codes and tokens are stored only as SHA-256 hashes; plaintext is emailed once.
# ---------------------------------------------------------------------------
import hashlib as _hashlib
import secrets as _secrets

EMAIL_CODE_TTL_MIN = 15
EMAIL_CODE_MAX_ATTEMPTS = 5
EMAIL_CODE_COOLDOWN_SEC = 60
INVITE_TTL_HOURS = 48


def _sha(*parts: str) -> str:
    return _hashlib.sha256(":".join(parts).encode("utf-8")).hexdigest()


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def create_email_verification(user_id: int, email: str, db_path: Path = DB_PATH) -> tuple[str | None, int]:
    """Returns (code, 0) or (None, seconds_to_wait) when asked again too soon."""
    email = email.strip().lower()
    now = datetime.now(timezone.utc)
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT created_at FROM email_verifications WHERE user_id = ?", (user_id,)).fetchone()
        if row:
            try:
                prev = datetime.fromisoformat(str(row["created_at"]).replace("Z", "+00:00"))
                wait = EMAIL_CODE_COOLDOWN_SEC - int((now - prev).total_seconds())
                if wait > 0:
                    return None, wait
            except ValueError:
                pass
        code = f"{_secrets.randbelow(1_000_000):06d}"
        conn.execute(
            "INSERT OR REPLACE INTO email_verifications (user_id, email, code_hash, attempts, created_at, expires_at) VALUES (?, ?, ?, 0, ?, ?)",
            (user_id, email, _sha("emailcode", str(user_id), email, code), _iso(now), _iso(now + timedelta(minutes=EMAIL_CODE_TTL_MIN))),
        )
    return code, 0


def check_email_verification(user_id: int, email: str, code: str, db_path: Path = DB_PATH) -> str:
    """Returns 'ok', 'invalid', 'expired' or 'locked'. Marks the address verified on success."""
    email = email.strip().lower()
    now = _iso(datetime.now(timezone.utc))
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM email_verifications WHERE user_id = ?", (user_id,)).fetchone()
        if not row or row["email"] != email:
            return "expired"
        if row["expires_at"] < now:
            conn.execute("DELETE FROM email_verifications WHERE user_id = ?", (user_id,))
            return "expired"
        if int(row["attempts"]) >= EMAIL_CODE_MAX_ATTEMPTS:
            return "locked"
        conn.execute("UPDATE email_verifications SET attempts = attempts + 1 WHERE user_id = ?", (user_id,))
        good = hmac_compare(row["code_hash"], _sha("emailcode", str(user_id), email, str(code).strip()))
        if not good:
            return "invalid"
        conn.execute("DELETE FROM email_verifications WHERE user_id = ?", (user_id,))
        conn.execute("UPDATE users SET email_verified = 1 WHERE id = ? AND lower(email) = ?", (user_id, email))
        return "ok"


def hmac_compare(a: str, b: str) -> bool:
    import hmac as _hmac
    return _hmac.compare_digest(a, b)


def create_admin_invite(email: str, created_by: int, db_path: Path = DB_PATH) -> str:
    email = email.strip().lower()
    token = _secrets.token_urlsafe(24)
    now = datetime.now(timezone.utc)
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE admin_invites SET revoked_at = ? WHERE email = ? AND used_at IS NULL AND revoked_at IS NULL",
            (_iso(now), email),
        )
        conn.execute(
            "INSERT INTO admin_invites (token_hash, email, created_by, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
            (_sha("admininvite", token), email, created_by, _iso(now), _iso(now + timedelta(hours=INVITE_TTL_HOURS))),
        )
    return token


def revoke_admin_invite(invite_id: int, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, email FROM admin_invites WHERE id = ? AND used_at IS NULL AND revoked_at IS NULL", (invite_id,)
        ).fetchone()
        if not row:
            return None
        conn.execute("UPDATE admin_invites SET revoked_at = ? WHERE id = ?", (_iso(datetime.now(timezone.utc)), invite_id))
        return dict(row)


def list_pending_invites(db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    now = _iso(datetime.now(timezone.utc))
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, email, created_at, expires_at FROM admin_invites WHERE used_at IS NULL AND revoked_at IS NULL AND expires_at > ? ORDER BY id DESC LIMIT 50",
            (now,),
        ).fetchall()
        return [dict(r) for r in rows]


def redeem_admin_invite(user_id: int, token: str, db_path: Path = DB_PATH) -> str:
    """Atomically promote a verified USER to ADMIN. Returns 'ok' or a failure reason:
    'invalid' (unknown/used/revoked/expired/other email), 'unverified', 'not_user'."""
    now = _iso(datetime.now(timezone.utc))
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        user = conn.execute("SELECT email, email_verified, role FROM users WHERE id = ?", (user_id,)).fetchone()
        if not user:
            return "invalid"
        if user["role"] != "USER":
            return "not_user"
        if not int(user["email_verified"] or 0) or not user["email"]:
            return "unverified"
        inv = conn.execute(
            "SELECT id, email FROM admin_invites WHERE token_hash = ? AND used_at IS NULL AND revoked_at IS NULL AND expires_at > ?",
            (_sha("admininvite", str(token).strip()), now),
        ).fetchone()
        if not inv or inv["email"] != str(user["email"]).strip().lower():
            return "invalid"
        conn.execute("UPDATE admin_invites SET used_at = ?, used_by = ? WHERE id = ?", (now, user_id, inv["id"]))
        conn.execute("UPDATE users SET role = 'ADMIN' WHERE id = ?", (user_id,))
        return "ok"


# ---------------------------------------------------------------------------
# Google sign-in: OAuth flows, user lifecycle, approval
# ---------------------------------------------------------------------------
USER_STATUSES = ("PENDING_CONSENT", "PENDING_APPROVAL", "ACTIVE", "DECLINED", "SUSPENDED", "RETIRED")
MAX_PENDING_APPROVALS = 100
OAUTH_FLOW_TTL_MIN = 10
_FULL_USER_COLS = (
    "id, username, display_name, role, email, phone, notify_channel, is_senior, email_verified, "
    "status, consent_at, approved_at, language, tax_slab, created_at"
)


def save_oauth_flow(state: str, session_id: str, nonce: str, verifier: str, fresh: bool, db_path: Path = DB_PATH) -> None:
    now = datetime.now(timezone.utc)
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM oauth_flows WHERE expires_at < ?", (_iso(now),))
        conn.execute(
            "INSERT INTO oauth_flows (state_hash, session_id, nonce, verifier, fresh, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (_sha("oauthstate", state), session_id, nonce, verifier, 1 if fresh else 0, _iso(now), _iso(now + timedelta(minutes=OAUTH_FLOW_TTL_MIN))),
        )


REAUTH_WINDOW_SECONDS = 600


def mark_session_reauthenticated(session_id: str, db_path: Path = DB_PATH) -> None:
    """Record that the person behind this signed-in session just re-entered their Google sign-in."""
    with get_connection(db_path) as conn:
        conn.execute("UPDATE sessions SET reauth_at = ? WHERE session_id = ? AND user_id IS NOT NULL", (utc_now_iso(), session_id))


def session_recently_reauthenticated(session_id: str, window_seconds: int = REAUTH_WINDOW_SECONDS, db_path: Path = DB_PATH) -> bool:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT reauth_at, user_id FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
    if not row or not row["user_id"] or not row["reauth_at"]:
        return False
    try:
        when = datetime.fromisoformat(str(row["reauth_at"]).replace("Z", "+00:00"))
    except ValueError:
        return False
    age = (datetime.now(timezone.utc) - when).total_seconds()
    return 0 <= age <= window_seconds


def consume_oauth_flow(state: str, session_id: str, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    """Single use. The flow must belong to the browser session that started it (blocks login CSRF)."""
    key = _sha("oauthstate", state)
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM oauth_flows WHERE state_hash = ?", (key,)).fetchone()
        if not row:
            return None
        conn.execute("DELETE FROM oauth_flows WHERE state_hash = ?", (key,))
        if row["expires_at"] < _iso(datetime.now(timezone.utc)) or not hmac_compare(row["session_id"], session_id):
            return None
        return dict(row)


def get_approval_required(db_path: Path = DB_PATH) -> bool:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = 'approval_required'").fetchone()
    return (row["value"] if row else "on") != "off"


def set_approval_required(required: bool, db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO app_settings (key, value, updated_at) VALUES ('approval_required', ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            ("on" if required else "off", utc_now_iso()),
        )


def get_user_full(user_id: int, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(f"SELECT {_FULL_USER_COLS} FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None


def export_personal_data(user_id: int, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    """Everything VaultStep keeps about one account, for the DPDP right to access (no internal keys)."""
    user = get_user_full(user_id, db_path=db_path)
    if not user:
        return None
    owner = f"user:{int(user_id)}"
    hidden = {"session_id", "owner_key", "password_hash", "mfa_secret", "id_hash"}

    def clean(rows: list[Any]) -> list[dict[str, Any]]:
        out = []
        for r in rows:
            d = {k: v for k, v in dict(r).items() if k not in hidden}
            for k in ("input_payload", "strategy_payload", "payload"):
                if isinstance(d.get(k), str):
                    try:
                        d[k] = json.loads(d[k])
                    except ValueError:
                        pass
            out.append(d)
        return out

    with get_connection(db_path) as conn:
        tables = {
            "deposits": "SELECT * FROM user_deposits WHERE owner_key = ? ORDER BY id",
            "equity_holdings": "SELECT * FROM equity_holdings WHERE owner_key = ? ORDER BY id",
            "rate_alerts": "SELECT * FROM rate_alerts WHERE owner_key = ? ORDER BY id",
            "plans": (
                "SELECT r.id AS request_id, r.mode, r.prompt_text, r.input_payload, r.created_at, s.policy_stance, s.strategy_payload "
                "FROM planner_requests r JOIN strategy_responses s ON s.request_id = r.id WHERE r.owner_key = ? ORDER BY r.id"
            ),
            "feedback": "SELECT * FROM user_feedback WHERE owner_key = ? ORDER BY id",
            "notifications": "SELECT * FROM notification_outbox WHERE owner_key = ? ORDER BY id",
            "learned_preferences": "SELECT * FROM learned_preferences WHERE owner_key = ?",
        }
        data = {name: clean(conn.execute(sql, (owner,)).fetchall()) for name, sql in tables.items()}
        g = conn.execute("SELECT google_sub FROM users WHERE id = ?", (user_id,)).fetchone()
    profile_keys = (
        "display_name", "email", "phone", "language", "tax_slab", "is_senior", "notify_channel",
        "role", "status", "created_at", "consent_at", "approved_at",
    )
    return {
        "exported_at": utc_now_iso(),
        "profile": {k: user.get(k) for k in profile_keys if k in user},
        "sign_in": {"provider": "Google", "google_account_id": g["google_sub"] if g else None},
        **data,
    }


def upsert_google_user(
    sub: str, email: str, name: str, superadmin_email: str = "", db_path: Path = DB_PATH
) -> tuple[dict[str, Any], bool]:
    """Find the account for a Google identity, or create it. Returns (user, created).

    The very first sign-in whose verified email equals ``superadmin_email`` becomes SUPERADMIN, but only
    while no active SUPERADMIN exists; everyone else is a USER. Email changes at Google just update our copy.
    """
    email = email.strip().lower()
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT id FROM users WHERE google_sub = ?", (sub,)).fetchone()
        if row:
            conn.execute("UPDATE users SET email = ?, email_verified = 1 WHERE id = ?", (email, row["id"]))
            if superadmin_email and email == superadmin_email.strip().lower():
                # The operator-configured owner email (verified by Google) always keeps the owner role, so a
                # mistaken role change can never lock the owner out of their own product.
                conn.execute("UPDATE users SET role = 'SUPERADMIN' WHERE id = ? AND status = 'ACTIVE' AND role != 'SUPERADMIN'", (row["id"],))
            uid, created = int(row["id"]), False
        else:
            has_owner = conn.execute("SELECT 1 FROM users WHERE role = 'SUPERADMIN' AND status != 'RETIRED'").fetchone()
            role = "SUPERADMIN" if (superadmin_email and email == superadmin_email.strip().lower() and not has_owner) else "USER"
            username = "g" + _sha("googleuser", sub)[:15]
            cur = conn.execute(
                "INSERT INTO users (username, display_name, role, email, phone, notify_channel, password_hash, email_verified, "
                "google_sub, status, language, created_at) VALUES (?, ?, ?, ?, '', 'IN_APP', '!', 1, ?, 'PENDING_CONSENT', '', ?)",
                (username, (name or email.split("@")[0])[:60], role, email, sub, utc_now_iso()),
            )
            uid, created = int(cur.lastrowid), True
    user = get_user_full(uid, db_path=db_path)
    assert user is not None
    return user, created


def complete_consent_and_profile(
    user_id: int,
    display_name: str,
    language: str,
    tax_slab: int | None,
    is_senior: bool,
    phone: str,
    approval_required: bool,
    db_path: Path = DB_PATH,
) -> dict[str, Any] | None:
    """User's own step: accept the consent notice and give basic details. Moves PENDING_CONSENT onward.
    Returns None if the account is not waiting for consent, or the approval queue is full."""
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT role, status FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row or row["status"] != "PENDING_CONSENT":
            return None
        needs_approval = approval_required and row["role"] != "SUPERADMIN"
        if needs_approval:
            pending = conn.execute("SELECT COUNT(*) AS n FROM users WHERE status = 'PENDING_APPROVAL'").fetchone()["n"]
            if int(pending) >= MAX_PENDING_APPROVALS:
                return None
        now = utc_now_iso()
        conn.execute(
            "UPDATE users SET display_name = ?, language = ?, tax_slab = ?, is_senior = ?, phone = ?, consent_at = ?, status = ?, "
            "approved_at = CASE WHEN ? THEN NULL ELSE ? END WHERE id = ?",
            (
                display_name[:60], language, tax_slab, 1 if is_senior else 0, phone[:20], now,
                "PENDING_APPROVAL" if needs_approval else "ACTIVE",
                1 if needs_approval else 0, now, user_id,
            ),
        )
    return get_user_full(user_id, db_path=db_path)


def decide_user_approval(user_id: int, approve: bool, actor_id: int, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    """SuperAdmin decision on a PENDING_APPROVAL account. Returns the updated user or None."""
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT status FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row or row["status"] != "PENDING_APPROVAL":
            return None
        conn.execute(
            "UPDATE users SET status = ?, approved_at = ?, approved_by = ? WHERE id = ?",
            ("ACTIVE" if approve else "DECLINED", utc_now_iso(), actor_id, user_id),
        )
    return get_user_full(user_id, db_path=db_path)


def set_user_suspended(user_id: int, suspended: bool, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    """Suspend an ACTIVE USER, or reinstate a SUSPENDED one. The SuperAdmin account cannot be suspended."""
    want_from, want_to = ("ACTIVE", "SUSPENDED") if suspended else ("SUSPENDED", "ACTIVE")
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT role, status FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row or row["role"] != "USER" or row["status"] != want_from:
            return None
        conn.execute("UPDATE users SET status = ? WHERE id = ?", (want_to, user_id))
        if suspended:
            conn.execute("DELETE FROM sessions WHERE user_id = ? OR pending_user_id = ?", (user_id, user_id))
    return get_user_full(user_id, db_path=db_path)


def list_pending_users(limit: int = 50, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, display_name, email, language, created_at FROM users WHERE status = 'PENDING_APPROVAL' ORDER BY id LIMIT ?",
            (max(1, min(int(limit), 200)),),
        ).fetchall()
        return [dict(r) for r in rows]


def attach_pending_user_to_session(session_id: str, user_id: int, db_path: Path = DB_PATH) -> str:
    """Sign-in for an account that is not ACTIVE yet (consent / approval pending, declined, suspended).

    The session records the identity in ``pending_user_id`` only. Every data path keys off ``sessions.user_id``,
    so such a session behaves exactly like a guest everywhere: default-deny by construction.
    """
    new_sid = str(uuid.uuid4())
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
        conn.execute(
            "INSERT INTO sessions (session_id, user_id, created_at, last_seen_at, consent_analytics, pending_user_id) VALUES (?, NULL, ?, ?, 0, ?)",
            (new_sid, now, now, user_id),
        )
    return new_sid


def get_pending_identity(session_id: str, db_path: Path = DB_PATH) -> tuple[dict[str, Any] | None, bool]:
    """Returns (user, promoted). If the waiting account has meanwhile become ACTIVE, the session is upgraded
    to a normal signed-in session and promoted=True is returned."""
    import os
    idle_limit = max(60, int(os.environ.get("VAULTSTEP_IDLE_TIMEOUT_SECONDS", "900")))
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT pending_user_id, last_seen_at, user_id FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if not row or not row["pending_user_id"] or row["user_id"]:
            return None, False
        try:
            last = datetime.fromisoformat(str(row["last_seen_at"]).replace("Z", "+00:00"))
            if (datetime.now(timezone.utc) - last).total_seconds() > idle_limit:
                conn.execute("UPDATE sessions SET pending_user_id = NULL WHERE session_id = ?", (session_id,))
                return None, False
        except ValueError:
            pass
        conn.execute("UPDATE sessions SET last_seen_at = ? WHERE session_id = ?", (utc_now_iso(), session_id))
        uid = int(row["pending_user_id"])
        user = conn.execute(f"SELECT {_FULL_USER_COLS} FROM users WHERE id = ?", (uid,)).fetchone()
        if not user:
            conn.execute("UPDATE sessions SET pending_user_id = NULL WHERE session_id = ?", (session_id,))
            return None, False
        user = dict(user)
        if user["status"] == "ACTIVE":
            conn.execute("UPDATE sessions SET user_id = ?, pending_user_id = NULL WHERE session_id = ?", (uid, session_id))
            return user, True
        return user, False


def clear_pending_identity(session_id: str, db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute("UPDATE sessions SET pending_user_id = NULL WHERE session_id = ?", (session_id,))


_AUDIT_ACTIONS = {
    "rates.publish", "users.change_role", "users.delete", "guests.purge",
    "invite.create", "invite.revoke", "invite.redeem", "invite.redeem_failed",
    "users.approve", "users.decline", "users.suspend", "users.reinstate", "settings.approval_mode",
}


def record_admin_audit(
    actor: dict[str, Any],
    action: str,
    target: str = "",
    detail: str = "",
    db_path: Path = DB_PATH,
) -> None:
    """Append-only trail of privileged actions. Never put passwords, codes, keys or money amounts in `detail`."""
    if action not in _AUDIT_ACTIONS:
        raise ValueError("Unknown audit action")
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO admin_audit_log (created_at, actor_user_id, actor_username, actor_role, action, target, detail) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (utc_now_iso(), int(actor["id"]), str(actor["username"]), str(actor["role"]), action, target[:80], detail[:200]),
        )


def list_admin_audit(limit: int = 50, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT created_at, actor_username, actor_role, action, target, detail FROM admin_audit_log ORDER BY id DESC LIMIT ?",
            (max(1, min(int(limit), 200)),),
        ).fetchall()
        return [dict(r) for r in rows]


def admin_update_user_role(user_id: int, new_role: str, db_path: Path = DB_PATH) -> bool:
    with get_connection(db_path) as conn:
        cur = conn.execute("UPDATE users SET role = ? WHERE id = ?", (new_role, user_id))
        return cur.rowcount > 0


def count_superadmins(db_path: Path = DB_PATH) -> int:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'SUPERADMIN'").fetchone()
        return int(row["c"]) if row else 0


def admin_delete_user(user_id: int, db_path: Path = DB_PATH) -> bool:
    user_owner = f"user:{user_id}"
    with get_connection(db_path) as conn:
        stmts: list[tuple[str, tuple[Any, ...]]] = [
            (f"DELETE FROM {tbl} WHERE owner_key = ?", (user_owner,))
            for tbl in ("notification_outbox", "user_deposits", "equity_holdings", "rate_alerts", "user_feedback", "strategy_responses", "planner_requests", "learned_preferences")
        ]
        stmts.append(("DELETE FROM sessions WHERE user_id = ? OR pending_user_id = ?", (user_id, user_id)))
        stmts.append(("DELETE FROM email_verifications WHERE user_id = ?", (user_id,)))
        stmts.append(("DELETE FROM users WHERE id = ?", (user_id,)))
        cursors = _execute_batch(conn, stmts)
        return cursors[-1].rowcount > 0


def admin_purge_dormant(active_session_id: str, dormant_days: int = 30, db_path: Path = DB_PATH) -> dict[str, int]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=dormant_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with get_connection(db_path) as conn:
        cur_guests = conn.execute(
            """
            DELETE FROM sessions
            WHERE user_id IS NULL
              AND session_id != ?
              AND (last_seen_at < ? OR (
                NOT EXISTS (SELECT 1 FROM planner_requests p WHERE p.session_id = sessions.session_id)
                AND NOT EXISTS (SELECT 1 FROM user_deposits d WHERE d.owner_key = 'sess:' || sessions.session_id)
              ))
            """,
            (active_session_id, cutoff),
        )
        return {"purged_guest_sessions": cur_guests.rowcount}


def superadmin_minimal_dashboard(db_path: Path = DB_PATH) -> dict[str, Any]:
    """What the owner needs even if the activity figures cannot be computed: approvals and the switch."""
    empty_page = paginate_list([], page=1, page_size=8)[1]
    return {
        "degraded": True,
        "summary": {
            "total_users": 0, "active_users": 0, "dormant_users": 0, "role_counts": {}, "guest_sessions_total": 0,
            "total_deposits": 0, "total_portfolio_inr": 0.0, "total_plans": 0, "lump_sum_plans": 0,
            "monthly_goal_plans": 0, "total_alerts": 0, "triggered_alerts": 0, "total_feedback": 0, "helpful_feedback": 0,
        },
        "per_user_activity": [],
        "user_pagination": dict(empty_page),
        "recent_activities": [],
        "recent_pagination": dict(empty_page),
        "audit_log": [],
        "pending_invites": [],
        "pending_users": list_pending_users(db_path=db_path),
        "approval_required": get_approval_required(db_path),
    }


def superadmin_activity_dashboard(
    dormant_days: int = 30,
    user_page: int = 1,
    recent_page: int = 1,
    page_size: int = 8,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    """Return platform-wide metrics, per-user activity breakdown, and recent activity feed."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=dormant_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with get_connection(db_path) as conn:
        c_users, c_aggs, c_rp, c_rd, c_ra = _execute_batch(
            conn,
            [
                (
                    """
                    SELECT u.id, u.username, u.display_name, u.role, u.status, u.created_at,
                           MAX(s.last_seen_at) AS last_seen_at,
                           (SELECT COUNT(*) FROM user_deposits d WHERE d.owner_key = 'user:' || u.id) AS deposit_count,
                           (SELECT COUNT(*) FROM planner_requests p WHERE p.owner_key = 'user:' || u.id) AS plans_count,
                           (SELECT MAX(p.created_at) FROM planner_requests p WHERE p.owner_key = 'user:' || u.id) AS last_plan_at,
                           (SELECT p.mode FROM planner_requests p WHERE p.owner_key = 'user:' || u.id ORDER BY p.id DESC LIMIT 1) AS last_plan_mode,
                           (SELECT COUNT(*) FROM rate_alerts a WHERE a.owner_key = 'user:' || u.id) AS alerts_count,
                           (SELECT COUNT(*) FROM user_feedback f WHERE f.owner_key = 'user:' || u.id) AS feedback_count
                    FROM users u
                    LEFT JOIN sessions s ON s.user_id = u.id
                    GROUP BY u.id
                    ORDER BY u.id ASC
                    """,
                    (),
                ),
                (
                    """
                    SELECT
                        (SELECT COUNT(*) FROM user_deposits) AS dep_cnt,
                        (SELECT COALESCE(SUM(principal_or_monthly_inr), 0) FROM user_deposits) AS dep_tot,
                        (SELECT COUNT(*) FROM planner_requests) AS plan_tot,
                        (SELECT COALESCE(SUM(CASE WHEN mode = 'lump_sum' THEN 1 ELSE 0 END), 0) FROM planner_requests) AS lump_cnt,
                        (SELECT COALESCE(SUM(CASE WHEN mode = 'monthly_goals' THEN 1 ELSE 0 END), 0) FROM planner_requests) AS goal_cnt,
                        (SELECT COUNT(*) FROM rate_alerts) AS alert_tot,
                        (SELECT COALESCE(SUM(CASE WHEN status = 'TRIGGERED' THEN 1 ELSE 0 END), 0) FROM rate_alerts) AS trig_cnt,
                        (SELECT COUNT(*) FROM user_feedback) AS fb_tot,
                        (SELECT COALESCE(SUM(CASE WHEN rating = 'helpful' THEN 1 ELSE 0 END), 0) FROM user_feedback) AS helpful_cnt,
                        (SELECT COUNT(*) FROM sessions WHERE user_id IS NULL) AS guest_total
                    """,
                    (),
                ),
                ("SELECT owner_key, mode, prompt_text, created_at FROM planner_requests ORDER BY id DESC LIMIT 25", ()),
                ("SELECT owner_key, bank_name, deposit_type, created_at FROM user_deposits ORDER BY id DESC LIMIT 20", ()),
                ("SELECT owner_key, bank_name, direction, target_rate, status, created_at FROM rate_alerts ORDER BY id DESC LIMIT 15", ()),
            ],
        )
        user_rows = c_users.fetchall()
        aggs = c_aggs.fetchone()

        role_counts = {"USER": 0, "ADMIN": 0, "SUPERADMIN": 0}
        per_user: list[dict[str, Any]] = []
        active_users = 0
        dormant_users = 0
        user_lookup: dict[str, str] = {}
        for r in user_rows:
            u = dict(r)
            last_seen = u["last_seen_at"]
            is_dormant = (last_seen is None) or (last_seen < cutoff)
            u["is_dormant"] = is_dormant
            per_user.append(u)
            role_counts[u["role"]] = role_counts.get(u["role"], 0) + 1
            if is_dormant:
                dormant_users += 1
            else:
                active_users += 1
            user_lookup[f"user:{u['id']}"] = f"@{u['username']} ({u['role']})"

        per_user.sort(
            key=lambda x: (x["last_plan_at"] or x["last_seen_at"] or x["created_at"] or ""),
            reverse=True,
        )

        recent: list[dict[str, Any]] = []
        for row in c_rp.fetchall():
            actor = user_lookup.get(row["owner_key"], "Guest Session")
            detail = f"Mode: {row['mode']}" + (f" · \"{row['prompt_text'][:48]}\"" if row["prompt_text"] else "")
            recent.append(
                {"timestamp": row["created_at"], "actor": actor, "action": "Planner Run", "detail": detail}
            )
        for row in c_rd.fetchall():
            actor = user_lookup.get(row["owner_key"], "Guest Session")
            recent.append(
                {
                    "timestamp": row["created_at"],
                    "actor": actor,
                    "action": f"Deposit ({row['deposit_type']})",
                    "detail": f"{row['bank_name']} ({row['deposit_type']})",
                }
            )
        for row in c_ra.fetchall():
            actor = user_lookup.get(row["owner_key"], "Guest Session")
            recent.append(
                {
                    "timestamp": row["created_at"],
                    "actor": actor,
                    "action": f"Rate Alert ({row['status']})",
                    "detail": f"{row['bank_name']} {row['direction']} {float(row['target_rate']):.2f}%",
                }
            )
        recent.sort(key=lambda r: r["timestamp"] or "", reverse=True)
        paged_users, user_pagination = paginate_list(per_user, page=user_page, page_size=page_size)
        paged_recent, recent_pagination = paginate_list(recent, page=recent_page, page_size=page_size)

        return {
            "summary": {
                "total_users": len(per_user),
                "active_users": active_users,
                "dormant_users": dormant_users,
                "role_counts": role_counts,
                "guest_sessions_total": int(aggs["guest_total"] or 0) if aggs else 0,
                "total_deposits": int(aggs["dep_cnt"] or 0) if aggs else 0,
                "total_portfolio_inr": round(float(aggs["dep_tot"] or 0.0), 2) if aggs else 0.0,
                "total_plans": int(aggs["plan_tot"] or 0) if aggs else 0,
                "lump_sum_plans": int(aggs["lump_cnt"] or 0) if aggs else 0,
                "monthly_goal_plans": int(aggs["goal_cnt"] or 0) if aggs else 0,
                "total_alerts": int(aggs["alert_tot"] or 0) if aggs else 0,
                "triggered_alerts": int(aggs["trig_cnt"] or 0) if aggs else 0,
                "total_feedback": int(aggs["fb_tot"] or 0) if aggs else 0,
                "helpful_feedback": int(aggs["helpful_cnt"] or 0) if aggs else 0,
            },
            "per_user_activity": paged_users,
            "user_pagination": user_pagination,
            "recent_activities": paged_recent,
            "recent_pagination": recent_pagination,
            "audit_log": list_admin_audit(30, db_path=db_path),
            "pending_invites": list_pending_invites(db_path=db_path),
            "pending_users": list_pending_users(db_path=db_path),
            "approval_required": get_approval_required(db_path),
        }
