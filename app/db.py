"""SQLite persistence layer with parameterized queries."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from app.config import DB_PATH


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def get_connection(db_path: Path = DB_PATH) -> Iterator[sqlite3.Connection]:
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


def init_db(db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'USER',
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                user_id INTEGER,
                created_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                consent_analytics INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS learned_preferences (
                session_id TEXT PRIMARY KEY,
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
                policy_stance TEXT NOT NULL,
                strategy_payload TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (request_id) REFERENCES planner_requests(id) ON DELETE CASCADE,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS user_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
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
            """
        )
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()]
        if "user_id" not in cols:
            conn.execute("ALTER TABLE sessions ADD COLUMN user_id INTEGER;")


def ensure_session(session_id: str, db_path: Path = DB_PATH) -> dict[str, Any]:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO sessions (session_id, created_at, last_seen_at, consent_analytics) VALUES (?, ?, ?, 0)",
                (session_id, now, now),
            )
            conn.execute(
                """
                INSERT INTO learned_preferences
                (session_id, preferred_bank_tiers, liquidity_weight, safety_first, split_rd_preference, notes_summary, updated_at)
                VALUES (?, ?, 0.5, 1, 1, ?, ?)
                """,
                (session_id, json.dumps(["PSU", "PRIVATE", "SFB"]), "Default balanced Indian saver profile", now),
            )
            row = conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        else:
            conn.execute(
                "UPDATE sessions SET last_seen_at = ? WHERE session_id = ?", (now, session_id)
            )
        return dict(row)


def set_analytics_consent(session_id: str, consent: bool, db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE sessions SET consent_analytics = ? WHERE session_id = ?",
            (1 if consent else 0, session_id),
        )


def get_preferences(session_id: str, db_path: Path = DB_PATH) -> dict[str, Any]:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM learned_preferences WHERE session_id = ?", (session_id,)
        ).fetchone()
        if not row:
            return {
                "preferred_bank_tiers": ["PSU", "PRIVATE", "SFB"],
                "liquidity_weight": 0.5,
                "safety_first": True,
                "split_rd_preference": True,
                "notes_summary": "Default balanced Indian saver profile",
            }
        data = dict(row)
        data["preferred_bank_tiers"] = json.loads(data["preferred_bank_tiers"])
        data["safety_first"] = bool(data["safety_first"])
        data["split_rd_preference"] = bool(data["split_rd_preference"])
        return data


def update_preferences(session_id: str, prefs: dict[str, Any], db_path: Path = DB_PATH) -> None:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE learned_preferences
            SET preferred_bank_tiers = ?, liquidity_weight = ?, safety_first = ?,
                split_rd_preference = ?, notes_summary = ?, updated_at = ?
            WHERE session_id = ?
            """,
            (
                json.dumps(prefs["preferred_bank_tiers"]),
                float(prefs["liquidity_weight"]),
                1 if prefs["safety_first"] else 0,
                1 if prefs["split_rd_preference"] else 0,
                prefs["notes_summary"],
                now,
                session_id,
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
) -> tuple[int, int]:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO planner_requests (session_id, mode, prompt_text, input_payload, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, mode, prompt_text, json.dumps(input_payload), now),
        )
        request_id = int(cur.lastrowid)
        cur2 = conn.execute(
            """
            INSERT INTO strategy_responses (request_id, session_id, policy_stance, strategy_payload, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (request_id, session_id, policy_stance, json.dumps(strategy_payload), now),
        )
        strategy_id = int(cur2.lastrowid)
        return request_id, strategy_id


def get_session_history(session_id: str, limit: int = 10, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT r.id AS request_id, r.mode, r.prompt_text, r.input_payload, r.created_at,
                   s.id AS strategy_id, s.policy_stance, s.strategy_payload
            FROM planner_requests r
            JOIN strategy_responses s ON s.request_id = r.id
            WHERE r.session_id = ?
            ORDER BY r.id DESC
            LIMIT ?
            """,
            (session_id, limit),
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
        cur = conn.execute(
            """
            INSERT INTO user_feedback (session_id, strategy_id, widget_area, rating, reason_tag, comment, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, strategy_id, widget_area, rating, reason_tag, comment, now),
        )
        return int(cur.lastrowid)


def get_session_feedback(session_id: str, limit: int = 10, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, strategy_id, widget_area, rating, reason_tag, comment, created_at
            FROM user_feedback
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id, limit),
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
        cur = conn.execute(
            """
            INSERT INTO rate_alerts (session_id, bank_id, bank_name, direction, target_rate, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?)
            """,
            (session_id, bank_id, bank_name, direction, target_rate, now),
        )
        return int(cur.lastrowid)


def get_rate_alerts(session_id: str, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, bank_id, bank_name, direction, target_rate, status, triggered_message, created_at, triggered_at
            FROM rate_alerts
            WHERE session_id = ?
            ORDER BY id DESC
            """,
            (session_id,),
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
    """DPDP Act 2023 user data erasure for current session."""
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM user_deposits WHERE owner_key = ?", (f"sess:{session_id}",))
        conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
    ensure_session(session_id, db_path)


def count_admin_users(db_path: Path = DB_PATH) -> int:
    """Return the total count of existing ADMIN and SUPERADMIN accounts."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM users WHERE role IN ('ADMIN', 'SUPERADMIN')"
        ).fetchone()
        return int(row["c"]) if row else 0


def create_user_with_bootstrap(
    username: str,
    display_name: str,
    role: str,
    password_hash: str,
    invite_ok: bool,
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
        if admin_count > 0:
            if role == "SUPERADMIN":
                return None, "SuperAdmin bootstrap is already complete; ask a SuperAdmin to promote your account."
            if role == "ADMIN" and not invite_ok:
                return None, "An Admin already exists; a valid Admin Invite Code is required."
        cur = conn.execute(
            """
            INSERT INTO users (username, display_name, role, password_hash, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (username, display_name, role, password_hash, now),
        )
        row = conn.execute(
            "SELECT id, username, display_name, role, created_at FROM users WHERE id = ?",
            (int(cur.lastrowid),),
        ).fetchone()
        return dict(row), None


def create_user(
    username: str,
    display_name: str,
    role: str,
    password_hash: str,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO users (username, display_name, role, password_hash, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (username, display_name, role, password_hash, now),
        )
        row = conn.execute(
            "SELECT id, username, display_name, role, created_at FROM users WHERE id = ?",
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
            "SELECT id, username, display_name, role, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


def attach_user_to_session(session_id: str, user_id: int, db_path: Path = DB_PATH) -> str:
    """Rotate session ID upon authentication to prevent session fixation, migrating guest data."""
    new_sid = str(uuid.uuid4())
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        old_row = conn.execute(
            "SELECT consent_analytics FROM sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
        consent = old_row["consent_analytics"] if old_row else 0
        conn.execute(
            "INSERT INTO sessions (session_id, user_id, created_at, last_seen_at, consent_analytics) VALUES (?, ?, ?, ?, ?)",
            (new_sid, user_id, now, now, consent),
        )
        # Migrate session-scoped records to the rotated session
        for tbl in ("learned_preferences", "planner_requests", "strategy_responses", "user_feedback", "rate_alerts"):
            conn.execute(f"UPDATE {tbl} SET session_id = ? WHERE session_id = ?", (new_sid, session_id))
        conn.execute(
            "UPDATE user_deposits SET owner_key = ? WHERE owner_key = ?",
            (f"user:{user_id}", f"sess:{session_id}"),
        )
        conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
    return new_sid


def detach_user_from_session(session_id: str, db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute("UPDATE sessions SET user_id = NULL WHERE session_id = ?", (session_id,))


def resolve_owner_key(session_id: str, db_path: Path = DB_PATH) -> tuple[str, dict[str, Any] | None]:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT user_id FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        user_id = row["user_id"] if row else None
    if user_id:
        user = get_user_by_id(int(user_id), db_path)
        if user:
            return f"user:{user['id']}", user
    return f"sess:{session_id}", None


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


def admin_list_users(dormant_days: int = 30, db_path: Path = DB_PATH) -> dict[str, Any]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=dormant_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT u.id, u.username, u.display_name, u.role, u.created_at,
                   MAX(s.last_seen_at) AS last_seen_at,
                   (SELECT COUNT(*) FROM user_deposits d WHERE d.owner_key = 'user:' || u.id) AS deposit_count
            FROM users u
            LEFT JOIN sessions s ON s.user_id = u.id
            GROUP BY u.id
            ORDER BY u.id ASC
            """
        ).fetchall()
        guest_total = conn.execute(
            "SELECT COUNT(*) AS c FROM sessions WHERE user_id IS NULL"
        ).fetchone()["c"]
        dormant_guests = conn.execute(
            """
            SELECT COUNT(*) AS c FROM sessions s
            WHERE s.user_id IS NULL
              AND (s.last_seen_at < ? OR (
                NOT EXISTS (SELECT 1 FROM planner_requests p WHERE p.session_id = s.session_id)
                AND NOT EXISTS (SELECT 1 FROM user_deposits d WHERE d.owner_key = 'sess:' || s.session_id)
              ))
            """,
            (cutoff,),
        ).fetchone()["c"]

        users = []
        for r in rows:
            u = dict(r)
            last_seen = u["last_seen_at"]
            u["is_dormant"] = (last_seen is None) or (last_seen < cutoff)
            users.append(u)
        return {
            "users": users,
            "guest_sessions_total": guest_total,
            "dormant_guest_sessions": dormant_guests,
        }


def admin_update_user_role(user_id: int, new_role: str, db_path: Path = DB_PATH) -> bool:
    with get_connection(db_path) as conn:
        cur = conn.execute("UPDATE users SET role = ? WHERE id = ?", (new_role, user_id))
        return cur.rowcount > 0


def admin_delete_user(user_id: int, db_path: Path = DB_PATH) -> bool:
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM user_deposits WHERE owner_key = ?", (f"user:{user_id}",))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        cur = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        return cur.rowcount > 0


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
