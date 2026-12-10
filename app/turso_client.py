"""Zero-dependency Turso (libSQL) Hrana v2 HTTP pipeline client compatible with sqlite3.Connection."""

from __future__ import annotations

import base64
import http.client
import json
import sqlite3
import ssl
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from app.telemetry import get_logger

_LOG = get_logger("turso")
_ORIG_URLOPEN = urllib.request.urlopen
_THREAD_POOL = threading.local()
_SSL_CONTEXT = ssl.create_default_context()


def normalize_turso_http_url(raw_url: str) -> str:
    """Convert libsql:// or https:// Turso URL into a clean HTTPS base URL without trailing slash."""
    url = str(raw_url or "").strip().rstrip("/")
    if url.startswith("libsql://"):
        url = "https://" + url[len("libsql://") :]
    return url


def encode_hrana_arg(val: Any) -> dict[str, Any]:
    """Encode Python scalar into a Turso Hrana tagged-value argument."""
    if val is None:
        return {"type": "null"}
    if isinstance(val, bool):
        return {"type": "integer", "value": "1" if val else "0"}
    if isinstance(val, int):
        return {"type": "integer", "value": str(val)}
    if isinstance(val, float):
        return {"type": "float", "value": val}
    if isinstance(val, (bytes, bytearray)):
        return {"type": "blob", "base64": base64.b64encode(bytes(val)).decode("ascii")}
    return {"type": "text", "value": str(val)}


def decode_hrana_cell(cell: dict[str, Any]) -> Any:
    """Decode a Turso Hrana result cell back into a native Python value."""
    ctype = cell.get("type")
    if ctype == "null":
        return None
    if ctype == "integer":
        return int(cell["value"])
    if ctype == "float":
        return float(cell["value"])
    if ctype == "blob":
        return base64.b64decode(cell.get("base64", ""))
    return cell.get("value")


class TursoRow(dict):
    """Dict-like row also supporting integer positional access like sqlite3.Row."""

    def __init__(self, col_names: list[str], values: list[Any]) -> None:
        super().__init__(zip(col_names, values))
        self._values = values

    def __getitem__(self, key: str | int) -> Any:
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


class TursoCursor:
    """Minimal sqlite3.Cursor-compatible wrapper over Turso execute results."""

    def __init__(
        self,
        rows: list[TursoRow] | None = None,
        rowcount: int = 0,
        lastrowid: int | None = None,
    ) -> None:
        self._rows = rows or []
        self._idx = 0
        self.rowcount = rowcount
        self.lastrowid = lastrowid

    def fetchone(self) -> TursoRow | None:
        if self._idx >= len(self._rows):
            return None
        row = self._rows[self._idx]
        self._idx += 1
        return row

    def fetchall(self) -> list[TursoRow]:
        rest = self._rows[self._idx :]
        self._idx = len(self._rows)
        return rest


class TursoConnection:
    """Drop-in sqlite3.Connection subset talking to Turso /v2/pipeline over HTTPS."""

    def __init__(self, base_url: str, auth_token: str, timeout: float = 4.5) -> None:
        self._base_url = normalize_turso_http_url(base_url)
        self._token = auth_token
        self._timeout = timeout
        self._baton: str | None = None
        self._in_tx = False
        self._fk_pending = False
        self._closed = False

    def _post_keepalive(self, payload: bytes) -> dict[str, Any]:
        parsed = urllib.parse.urlsplit(f"{self._base_url}/v2/pipeline")
        scheme = parsed.scheme.lower()
        host = parsed.hostname or ""
        port = parsed.port or (443 if scheme == "https" else 80)
        req_path = parsed.path or "/v2/pipeline"
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "Connection": "keep-alive",
        }
        conns: dict[tuple[str, str, int], http.client.HTTPConnection] = getattr(_THREAD_POOL, "conns", None) or {}
        _THREAD_POOL.conns = conns
        key = (scheme, host, port)

        for attempt in range(2):
            conn = conns.get(key)
            if conn is None:
                conn = (
                    http.client.HTTPSConnection(host, port, timeout=self._timeout, context=_SSL_CONTEXT)
                    if scheme == "https"
                    else http.client.HTTPConnection(host, port, timeout=self._timeout)
                )
                conns[key] = conn
            try:
                conn.request("POST", req_path, body=payload, headers=headers)
                resp = conn.getresponse()
                raw = resp.read()
                if resp.status >= 400:
                    err_text = raw.decode("utf-8", errors="replace")
                    _LOG.warning(
                        "Turso pipeline HTTP error status=%s",
                        resp.status,
                        extra={"event": "turso.http_error", "status": resp.status},
                    )
                    raise sqlite3.OperationalError(f"Turso storage HTTP {resp.status}: {err_text[:80]}")
                return json.loads(raw.decode("utf-8"))
            except sqlite3.Error:
                raise
            except (http.client.HTTPException, OSError, TimeoutError, json.JSONDecodeError) as exc:
                conns.pop(key, None)
                try:
                    conn.close()
                except Exception:
                    pass
                if attempt == 0 and isinstance(exc, http.client.HTTPException):
                    continue
                _LOG.warning(
                    "Turso pipeline connection failure: %s",
                    type(exc).__name__,
                    extra={"event": "turso.conn_error"},
                )
                raise sqlite3.OperationalError("Turso remote storage connection error.") from exc
        raise sqlite3.OperationalError("Turso remote storage connection error.")

    def _post_pipeline(self, requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
        payload = json.dumps({"baton": self._baton, "requests": requests}).encode("utf-8")
        if urllib.request.urlopen is not _ORIG_URLOPEN:
            req = urllib.request.Request(
                f"{self._base_url}/v2/pipeline",
                data=payload,
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="replace")
                _LOG.warning("Turso pipeline HTTP error status=%s", exc.code, extra={"event": "turso.http_error", "status": exc.code})
                raise sqlite3.OperationalError(f"Turso storage HTTP {exc.code}: {err_body[:80]}") from exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                _LOG.warning("Turso pipeline connection failure: %s", type(exc).__name__, extra={"event": "turso.conn_error"})
                raise sqlite3.OperationalError("Turso remote storage connection error.") from exc
        else:
            data = self._post_keepalive(payload)

        if data.get("base_url"):
            self._base_url = str(data["base_url"]).rstrip("/")
        self._baton = data.get("baton")

        results = data.get("results", [])
        for entry in results:
            if entry.get("type") == "error":
                msg = str(entry.get("error", {}).get("message", "Turso SQL execution error"))
                lower = msg.lower()
                if "constraint" in lower or "unique" in lower or "foreign key" in lower:
                    raise sqlite3.IntegrityError(msg)
                raise sqlite3.OperationalError(msg)
        return results

    @staticmethod
    def _parse_execute_result(res_entry: dict[str, Any]) -> TursoCursor:
        result = res_entry.get("response", {}).get("result", {})
        cols = [str(c.get("name", f"col_{i}")) for i, c in enumerate(result.get("cols", []))]
        rows: list[TursoRow] = []
        for raw_row in result.get("rows", []):
            decoded = [decode_hrana_cell(cell) for cell in raw_row]
            rows.append(TursoRow(cols, decoded))
        raw_rowid = result.get("last_insert_rowid")
        lastrowid = int(raw_rowid) if raw_rowid is not None and str(raw_rowid) != "" else None
        rowcount = int(result.get("affected_row_count") or 0)
        return TursoCursor(rows=rows, rowcount=rowcount, lastrowid=lastrowid)

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> TursoCursor:
        stripped = sql.strip()
        upper = stripped.upper()
        # Turso manages WAL server-side; defer PRAGMA foreign_keys to first actual pipeline batch
        if upper.startswith("PRAGMA JOURNAL_MODE"):
            return TursoCursor()
        if upper.startswith("PRAGMA FOREIGN_KEYS"):
            self._fk_pending = True
            return TursoCursor()

        if upper.startswith("BEGIN"):
            reqs: list[dict[str, Any]] = []
            if self._fk_pending:
                reqs.append({"type": "execute", "stmt": {"sql": "PRAGMA foreign_keys=ON"}})
                self._fk_pending = False
            if self._in_tx:
                # Commit prior scoped write transaction inside the same roundtrip before explicit BEGIN
                reqs.append({"type": "execute", "stmt": {"sql": "COMMIT"}})
            reqs.append({"type": "execute", "stmt": {"sql": stripped}})
            self._post_pipeline(reqs)
            self._in_tx = True
            return TursoCursor()

        if upper in ("COMMIT", "COMMIT;"):
            if self._in_tx:
                self._post_pipeline([{"type": "execute", "stmt": {"sql": "COMMIT"}}])
                self._in_tx = False
            return TursoCursor()

        if upper in ("ROLLBACK", "ROLLBACK;"):
            if self._in_tx:
                self._post_pipeline([{"type": "execute", "stmt": {"sql": "ROLLBACK"}}])
                self._in_tx = False
            return TursoCursor()

        reqs = []
        if self._fk_pending:
            reqs.append({"type": "execute", "stmt": {"sql": "PRAGMA foreign_keys=ON"}})
            self._fk_pending = False
        is_write = upper.startswith(("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP"))
        if is_write and not self._in_tx:
            reqs.append({"type": "execute", "stmt": {"sql": "BEGIN"}})
            self._in_tx = True

        stmt: dict[str, Any] = {"sql": sql}
        if params:
            stmt["args"] = [encode_hrana_arg(p) for p in params]
        reqs.append({"type": "execute", "stmt": stmt})

        results = self._post_pipeline(reqs)
        return self._parse_execute_result(results[-1])

    def execute_batch(
        self,
        statements: list[tuple[str, tuple[Any, ...] | list[Any]]],
        close: bool = False,
    ) -> list[TursoCursor]:
        """Run multiple SQL statements in one /v2/pipeline HTTP call, optionally closing stream."""
        if not statements:
            if close and not self._closed:
                self.commit_and_close()
            return []
        reqs: list[dict[str, Any]] = []
        if self._fk_pending:
            reqs.append({"type": "execute", "stmt": {"sql": "PRAGMA foreign_keys=ON"}})
            self._fk_pending = False

        has_writes = any(
            sql.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP"))
            for sql, _ in statements
        )
        opened_tx_here = False
        if has_writes and not self._in_tx:
            reqs.append({"type": "execute", "stmt": {"sql": "BEGIN"}})
            self._in_tx = True
            opened_tx_here = True

        stmt_indices: list[int] = []
        for sql, params in statements:
            stmt: dict[str, Any] = {"sql": sql}
            if params:
                stmt["args"] = [encode_hrana_arg(p) for p in params]
            stmt_indices.append(len(reqs))
            reqs.append({"type": "execute", "stmt": stmt})

        should_close = bool(close and (not self._in_tx or opened_tx_here))
        if should_close:
            if self._in_tx:
                reqs.append({"type": "execute", "stmt": {"sql": "COMMIT"}})
                self._in_tx = False
            reqs.append({"type": "close"})

        results = self._post_pipeline(reqs)
        if should_close:
            self._baton = None
            self._closed = True
        return [
            self._parse_execute_result(results[idx]) if idx < len(results) else TursoCursor()
            for idx in stmt_indices
        ]

    def executescript(self, script: str) -> None:
        statements = [s.strip() for s in script.split(";") if s.strip()]
        if not statements:
            return
        reqs: list[dict[str, Any]] = []
        if self._fk_pending:
            reqs.append({"type": "execute", "stmt": {"sql": "PRAGMA foreign_keys=ON"}})
            self._fk_pending = False
        for stmt in statements:
            reqs.append({"type": "execute", "stmt": {"sql": stmt}})
        self._post_pipeline(reqs)

    def executemany(self, sql: str, seq_of_params: list[tuple[Any, ...]] | list[list[Any]]) -> TursoCursor:
        rows_list = list(seq_of_params)
        if not rows_list:
            return TursoCursor()
        reqs: list[dict[str, Any]] = []
        if self._fk_pending:
            reqs.append({"type": "execute", "stmt": {"sql": "PRAGMA foreign_keys=ON"}})
            self._fk_pending = False
        if not self._in_tx:
            reqs.append({"type": "execute", "stmt": {"sql": "BEGIN"}})
            self._in_tx = True
        for params in rows_list:
            reqs.append(
                {
                    "type": "execute",
                    "stmt": {"sql": sql, "args": [encode_hrana_arg(p) for p in params]},
                }
            )
        results = self._post_pipeline(reqs)
        return self._parse_execute_result(results[-1])

    def commit_and_close(self) -> None:
        """Commit open transaction (if any) and close stream baton in a single HTTP request."""
        if self._closed:
            return
        reqs: list[dict[str, Any]] = []
        if self._in_tx:
            reqs.append({"type": "execute", "stmt": {"sql": "COMMIT"}})
            self._in_tx = False
        if self._baton:
            reqs.append({"type": "close"})
        self._closed = True
        if reqs:
            try:
                self._post_pipeline(reqs)
            except sqlite3.Error:
                if not reqs or reqs[0].get("stmt", {}).get("sql") == "COMMIT":
                    raise
            finally:
                self._baton = None

    def commit(self) -> None:
        if self._in_tx:
            self._post_pipeline([{"type": "execute", "stmt": {"sql": "COMMIT"}}])
            self._in_tx = False

    def rollback(self) -> None:
        if self._in_tx:
            try:
                self._post_pipeline([{"type": "execute", "stmt": {"sql": "ROLLBACK"}}])
            except sqlite3.Error:
                pass
            finally:
                self._in_tx = False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._baton:
            try:
                self._post_pipeline([{"type": "close"}])
            except sqlite3.Error:
                pass
            finally:
                self._baton = None
