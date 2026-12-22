"""HTTP server routing pages, static assets, SEO files, and secured JSON APIs."""

from __future__ import annotations

import json
import mimetypes
import re
import sqlite3
import time
import uuid
from datetime import date, timedelta
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from app.agent_engine import (
    SAMPLE_EQUITY_HOLDINGS,
    analyze_equity_wealth_bridge,
    parse_holdings_file,
    run_vaultstep_copilot,
)
from app.ai_layer import apply_feedback_learning, generate_strategy_narrative, parse_natural_language_goal, understand_natural_goal
from app import google_auth
from app.planner_guard import GUARD_MESSAGES, check_planner_prompt
from app.profile_rules import validate_consent_payload
from app.assets import (
    FAVICON_SVG,
    get_apple_touch_png,
    get_favicon_32_png,
    get_og_image_png,
)
from app.config import ADMIN_INVITE_CODE, DB_PATH, IS_VERCEL, SESSION_COOKIE_NAME, SESSION_MAX_AGE_SECONDS, STATIC_DIR, TRUST_PROXY
from app.db import (
    add_user_deposit,
    add_user_deposits_bulk,
    admin_delete_user,
    admin_list_users,
    admin_purge_dormant,
    admin_update_user_role,
    attach_user_to_session,
    attach_pending_user_to_session,
    clear_pending_identity,
    complete_consent_and_profile,
    consume_oauth_flow,
    decide_user_approval,
    get_approval_required,
    get_pending_identity,
    save_oauth_flow,
    set_approval_required,
    set_user_suspended,
    upsert_google_user,
    clear_equity_holdings,
    connection_scope,
    count_admin_users,
    count_superadmins,
    create_user_with_bootstrap,
    delete_user_deposit,
    delete_user_passkey,
    detach_user_from_session,
    ensure_session,
    get_admin_and_superadmin_counts,
    get_connection,
    utc_now_iso,
    get_global_feedback_stats,
    get_mfa_policy,
    get_passkey_by_credential_id,
    get_preferences,
    get_preferences_with_owner,
    get_rate_alerts,
    get_session_bundle,
    get_session_feedback,
    get_session_history,
    get_session_public_stats,
    get_user_mfa_state,
    get_user_passkeys,
    pop_webauthn_challenge,
    save_user_passkey,
    save_webauthn_challenge,
    set_mfa_policy,
    set_user_mfa_enabled,
    set_user_totp_secret,
    update_passkey_sign_count,
    get_user_by_id,
    get_user_by_username,
    init_db,
    is_turso_active,
    list_equity_holdings,
    list_user_deposits,
    list_user_notifications_paginated,
    log_analytics_event,
    paginate_list,
    replace_equity_holdings_bulk,
    reset_session_data,
    resolve_owner_key,
    save_feedback,
    save_plan_interaction,
    save_rate_alert,
    set_analytics_consent,
    superadmin_activity_dashboard,
    update_user_notification_settings,
    update_user_senior_flag,
    record_admin_audit,
    EMAIL_CODE_TTL_MIN,
    INVITE_TTL_HOURS,
    create_email_verification,
    check_email_verification,
    create_admin_invite,
    revoke_admin_invite,
    redeem_admin_invite,
)
from app.math_engine import plan_lump_sum_strategy, plan_monthly_goals_strategy
from app.notifications import (
    dispatch_via_channel,
    dispatch_triggered_rate_alerts,
    expand_delivery_targets,
    send_test_notification_for_user,
    sync_maturity_notifications_for_owner,
)
from app.pages import (
    render_404_page,
    render_account_page,
    render_home_page,
    render_portfolio_page,
    render_privacy_page,
    render_rates_page,
    render_terms_page,
    render_thank_you_page,
)
from app.portfolio import enrich_portfolio, get_bank_name_map
from app.rates_policy import get_all_rates, seed_rates_if_empty, simulate_rate_change
from app.security import (
    DUMMY_PBKDF2_HASH,
    SlidingWindowRateLimiter,
    VALID_ROLES,
    ValidationError,
    contains_sensitive_indian_id,
    generate_csrf_token,
    hash_password,
    is_admin_role,
    has_permission,
    can_delete_user,
    is_same_origin_request,
    is_valid_admin_invite,
    sanitize_text,
    security_headers,
    sign_session_id,
    validate_deposit_payload,
    validate_login_payload,
    validate_lump_sum_payload,
    validate_monthly_goals_payload,
    validate_notification_settings_payload,
    validate_register_payload,
    verify_csrf_token,
    verify_password,
    verify_session_token,
)

from app.telemetry import (
    configure_logging,
    current_trace_context,
    format_traceparent,
    get_logger,
    otel_status,
    parse_traceparent,
    quiet_logs,
    start_span,
)

MAX_JSON_BODY_BYTES = 64 * 1024
MAX_EQUITY_BODY_BYTES = 750 * 1024
_LOG = get_logger("server")
_DB_GET_PATHS = {
    "/auth/google/start",
    "/auth/google/callback",
    "/api/session",
    "/api/portfolio",
    "/api/equity",
    "/api/notifications",
    "/api/rates",
    "/api/admin/users",
    "/api/superadmin/dashboard",
}


class VaultStepHandler(BaseHTTPRequestHandler):
    server_version = "VaultStep/1.0"

    @property
    def db_path(self) -> Path:
        return getattr(self.server, "db_path", DB_PATH)

    @property
    def rate_limiter(self) -> SlidingWindowRateLimiter:
        return getattr(self.server, "rate_limiter")

    @property
    def auth_rate_limiter(self) -> SlidingWindowRateLimiter:
        if not hasattr(self.server, "auth_rate_limiter"):
            self.server.auth_rate_limiter = SlidingWindowRateLimiter(max_requests=8, window_seconds=60)  # type: ignore[attr-defined]
        return getattr(self.server, "auth_rate_limiter")

    @property
    def admin_rate_limiter(self) -> SlidingWindowRateLimiter:
        if not hasattr(self.server, "admin_rate_limiter"):
            self.server.admin_rate_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)  # type: ignore[attr-defined]
        return getattr(self.server, "admin_rate_limiter")

    def log_message(self, format: str, *args: Any) -> None:
        if getattr(self.server, "quiet", False):
            return
        _LOG.debug(format, *args)

    def _client_ip(self) -> str:
        if TRUST_PROXY:
            xff = (self.headers.get("X-Forwarded-For") or "").split(",", 1)[0].strip()
            xri = (self.headers.get("X-Real-IP") or "").strip()
            if xff:
                return xff[:64]
            if xri:
                return xri[:64]
        return self.client_address[0] if self.client_address else "local"

    def _is_https(self) -> bool:
        proto = (self.headers.get("X-Forwarded-Proto") or "").split(",", 1)[0].strip().lower()
        return proto == "https" or IS_VERCEL

    @staticmethod
    def _parse_int_arg(qs: dict[str, list[str]], key: str, default: int, lo: int, hi: int) -> int:
        try:
            val = int(qs.get(key, [str(default)])[0])
        except (TypeError, ValueError):
            return default
        return max(lo, min(hi, val))

    def _ensure_db_ready(self) -> None:
        cb = getattr(self.server, "ensure_db_ready", None)
        if callable(cb):
            cb(self.db_path)
        elif getattr(self.server, "lazy_db_init", False):
            init_db(self.db_path)

    def _resolve_session(self, touch_db: bool = True) -> tuple[str, bool]:
        raw_cookie = self.headers.get("Cookie", "")
        jar = cookies.SimpleCookie()
        try:
            jar.load(raw_cookie)
        except cookies.CookieError:
            jar = cookies.SimpleCookie()
        morsel = jar.get(SESSION_COOKIE_NAME)
        sid = verify_session_token(morsel.value if morsel else None)
        is_new = False
        if sid is None:
            sid = str(uuid.uuid4())
            is_new = True
        if touch_db:
            ensure_session(sid, self.db_path)
        return sid, is_new

    def _send_common_headers(self, content_type: str, sid: str | None = None, is_new: bool = False) -> None:
        self.send_header("Content-Type", content_type)
        for k, v in security_headers().items():
            self.send_header(k, v)
        trace_id, span_id = current_trace_context()
        if trace_id != "-":
            self.send_header("X-Trace-Id", trace_id)
            if span_id != "-":
                self.send_header("traceparent", format_traceparent(trace_id, span_id))
        if self._is_https():
            self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if sid and is_new:
            signed = sign_session_id(sid)
            sec_flag = "; Secure" if self._is_https() else ""
            self.send_header(
                "Set-Cookie",
                f"{SESSION_COOKIE_NAME}={signed}; Path=/; Max-Age={SESSION_MAX_AGE_SECONDS}; HttpOnly; SameSite=Lax{sec_flag}",
            )

    def _send_redirect(self, location: str, sid: str | None = None, is_new: bool = False) -> None:
        """Same-site redirect only (callers pass fixed paths or the Google authorization URL)."""
        self._last_status = 302
        self.send_response(302)
        self._send_common_headers("text/plain; charset=utf-8", sid, is_new)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _google_start(self, sid: str, is_new: bool, qs: dict[str, list[str]]) -> None:
        if not google_auth.is_configured():
            self._send_redirect("/account?signin_error=not_configured", sid, is_new)
            return
        ok, _retry = self.auth_rate_limiter.allow(f"gstart:{self._client_ip()}")
        if not ok:
            self._send_redirect("/account?signin_error=rate_limited", sid, is_new)
            return
        flow = google_auth.new_flow()
        fresh = qs.get("fresh", ["0"])[0] == "1"
        save_oauth_flow(flow["state"], sid, flow["nonce"], flow["verifier"], fresh, db_path=self.db_path)
        self._send_redirect(google_auth.build_auth_url(flow, fresh=fresh), sid, is_new)

    def _google_callback(self, qs: dict[str, list[str]], sid: str, is_new: bool) -> None:
        def fail(code: str) -> None:
            _LOG.warning("Google sign-in failed: %s", code, extra={"event": "auth.google_failed", "status": 302})
            self._send_redirect(f"/account?signin_error={code}", sid, is_new)

        if not google_auth.is_configured():
            fail("not_configured")
            return
        if qs.get("error"):
            fail("access_denied")
            return
        code = (qs.get("code") or [""])[0]
        state = (qs.get("state") or [""])[0]
        if not code or not state or len(code) > 2048 or len(state) > 256:
            fail("bad_request")
            return
        flow = consume_oauth_flow(state, sid, db_path=self.db_path)
        if not flow:
            fail("session_mismatch")
            return
        try:
            tokens = google_auth.exchange_code(code, flow["verifier"])
            identity = google_auth.validate_claims(google_auth.decode_id_token_claims(tokens["id_token"]), flow["nonce"])
        except google_auth.GoogleAuthError as exc:
            fail(exc.code)
            return
        user, created = upsert_google_user(
            identity["sub"], identity["email"], identity["name"], google_auth.superadmin_email(), db_path=self.db_path
        )
        if user["status"] == "ACTIVE":
            new_sid = attach_user_to_session(sid, int(user["id"]), db_path=self.db_path)
        else:
            new_sid = attach_pending_user_to_session(sid, int(user["id"]), db_path=self.db_path)
        _LOG.info(
            "Google sign-in ok role=%s status=%s created=%s", user["role"], user["status"], created,
            extra={"event": "auth.google_login", "status": 302},
        )
        self._send_redirect("/account", new_sid, True)

    def _notify_email(self, to: str, subject: str, body: str) -> None:
        """Best-effort mail; the app never fails or leaks details if mail is unavailable."""
        try:
            dispatch_via_channel("EMAIL", to, subject, body)
        except Exception:  # noqa: BLE001
            _LOG.warning("Notification email could not be sent", extra={"event": "mail.failed"})

    def _send_html(self, status: int, body: str, sid: str, is_new: bool) -> None:
        self._last_status = status
        encoded = body.encode("utf-8")
        self.send_response(status)
        self._send_common_headers("text/html; charset=utf-8", sid, is_new)
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, private")
        self.send_header("Pragma", "no-cache")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _send_bytes(self, status: int, content_type: str, data: bytes, cache: str = "public, max-age=86400") -> None:
        self._last_status = status
        self.send_response(status)
        self._send_common_headers(content_type)
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, status: int, payload: dict[str, Any], sid: str | None = None, is_new: bool = False) -> None:
        self._last_status = status
        encoded = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self._send_common_headers("application/json; charset=utf-8", sid, is_new)
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, private")
        self.send_header("Pragma", "no-cache")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _read_json_body(self, max_bytes: int = MAX_JSON_BODY_BYTES) -> dict[str, Any]:
        ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype and ctype != "application/json":
            raise ValidationError({"body": "Content-Type must be application/json."})
        length_str = self.headers.get("Content-Length", "0")
        try:
            length = int(length_str)
        except ValueError:
            raise ValidationError({"body": "Invalid Content-Length header."})
        if length <= 0 or length > max_bytes:
            raise ValidationError({"body": "Request payload size out of bounds."})
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValidationError({"body": "Malformed JSON payload."})
        if not isinstance(data, dict):
            raise ValidationError({"body": "JSON payload must be an object."})
        return data

    def _check_rate_limit(self, sid: str) -> bool:
        client_ip = self._client_ip()
        allowed, retry_after = self.rate_limiter.allow(f"{client_ip}:{sid}")
        if not allowed:
            self._last_status = 429
            _LOG.warning(
                "Rate limit exceeded method=%s path=%s retry_after=%ds",
                self.command,
                urlparse(self.path).path,
                retry_after,
                extra={"method": self.command, "path": urlparse(self.path).path, "status": 429, "event": "rate_limit"},
            )
            self.send_response(429)
            self._send_common_headers("application/json; charset=utf-8")
            self.send_header("Retry-After", str(retry_after))
            body = json.dumps({"error": "Rate limit exceeded. Please retry shortly."}).encode("utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return False
        return True

    def _require_same_origin(self, sid: str) -> bool:
        if not is_same_origin_request(self.headers):
            _LOG.warning(
                "Cross-origin state mutation blocked method=%s path=%s",
                self.command,
                urlparse(self.path).path,
                extra={"method": self.command, "path": urlparse(self.path).path, "status": 403, "event": "origin_mismatch"},
            )
            self._send_json(403, {"error": "Cross-origin requests are not permitted."}, sid, False)
            return False
        return True

    def _check_admin_rate_limit(self, sid: str) -> bool:
        client_ip = self._client_ip()
        allowed, retry_after = self.admin_rate_limiter.allow(f"admin:{client_ip}:{sid}")
        if not allowed:
            self._last_status = 429
            _LOG.warning(
                "Admin rate limit exceeded method=%s path=%s",
                self.command,
                urlparse(self.path).path,
                extra={"method": self.command, "path": urlparse(self.path).path, "status": 429, "event": "admin_rate_limit"},
            )
            self._send_json(429, {"error": f"Too many admin requests. Retry in {retry_after}s."}, sid, False)
            return False
        return True

    def _require_csrf(self, sid: str) -> bool:
        token = self.headers.get("X-CSRF-Token")
        if not verify_csrf_token(sid, token):
            _LOG.warning(
                "CSRF validation failed method=%s path=%s",
                self.command,
                urlparse(self.path).path,
                extra={"method": self.command, "path": urlparse(self.path).path, "status": 403, "event": "csrf_failed"},
            )
            self._send_json(403, {"error": "Invalid or missing CSRF token."}, sid, False)
            return False
        return True

    def _emit_request_log(self, method: str, path: str, started_at: float) -> None:
        dur_ms = round((time.perf_counter() - started_at) * 1000.0, 2)
        status = getattr(self, "_last_status", 200)
        extra = {"method": method, "path": path, "status": status, "duration_ms": dur_ms}
        if status >= 500:
            return
        if status >= 400:
            _LOG.warning("HTTP %s %s -> %d (%.2fms)", method, path, status, dur_ms, extra={**extra, "event": "http.warn"})
        elif method == "POST" or path.startswith("/api/") or path in {
            "/", "/portfolio", "/equity", "/rates", "/account", "/privacy", "/terms", "/thank-you"
        }:
            _LOG.info("HTTP %s %s -> %d (%.2fms)", method, path, status, dur_ms, extra={**extra, "event": "http.access"})
        else:
            _LOG.debug("HTTP %s %s -> %d (%.2fms)", method, path, status, dur_ms, extra={**extra, "event": "http.asset"})

    def _try_stateless_get(self, path: str) -> bool:
        """Serve static assets, SEO files, and /api/health without touching database sessions."""
        if path == "/favicon.svg":
            self._send_bytes(200, "image/svg+xml", FAVICON_SVG.encode("utf-8"))
            return True
        if path in ("/favicon-32x32.png", "/favicon.ico"):
            self._send_bytes(200, "image/png", get_favicon_32_png())
            return True
        if path == "/apple-touch-icon.png":
            self._send_bytes(200, "image/png", get_apple_touch_png())
            return True
        if path == "/og-image.png":
            self._send_bytes(200, "image/png", get_og_image_png())
            return True
        if path == "/robots.txt":
            txt = "User-agent: *\nAllow: /\nDisallow: /api/\nSitemap: /sitemap.xml\n"
            self._send_bytes(200, "text/plain; charset=utf-8", txt.encode("utf-8"), cache="public, max-age=3600")
            return True
        if path == "/sitemap.xml":
            xml = (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                "  <url><loc>/</loc><priority>1.0</priority></url>\n"
                "  <url><loc>/portfolio</loc><priority>0.9</priority></url>\n"
                "  <url><loc>/equity</loc><priority>0.7</priority></url>\n"
                "  <url><loc>/rates</loc><priority>0.9</priority></url>\n"
                "  <url><loc>/account</loc><priority>0.7</priority></url>\n"
                "  <url><loc>/privacy</loc><priority>0.5</priority></url>\n"
                "  <url><loc>/terms</loc><priority>0.5</priority></url>\n"
                "</urlset>\n"
            )
            self._send_bytes(200, "application/xml; charset=utf-8", xml.encode("utf-8"), cache="public, max-age=3600")
            return True
        if path.startswith("/static/"):
            rel = path[len("/static/") :]
            target = (STATIC_DIR / rel).resolve()
            if target.is_relative_to(STATIC_DIR.resolve()) and target.is_file():
                ctype, _ = mimetypes.guess_type(str(target))
                self._send_bytes(200, ctype or "application/octet-stream", target.read_bytes(), cache="public, max-age=300")
                return True
            return False
        if path == "/api/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "service": "VaultStep",
                    "storage": "turso" if is_turso_active(self.db_path) else "sqlite",
                    "telemetry": otel_status(),
                },
            )
            return True
        return False

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        trace_id, parent_span_id = parse_traceparent(self.headers.get("Traceparent"))
        t0 = time.perf_counter()
        self._last_status = 200
        with quiet_logs(getattr(self.server, "quiet", False)):
            with start_span("http.request", {"method": "GET", "path": path}, trace_id=trace_id, parent_span_id=parent_span_id):
                sid: str | None = None
                is_new = False
                try:
                    if self._try_stateless_get(path):
                        return
                    if path not in _DB_GET_PATHS:
                        sid, is_new = self._resolve_session(touch_db=False)
                        csrf = generate_csrf_token(sid)
                        self._handle_get(parsed, path, sid, is_new, csrf)
                        return
                    with connection_scope(self.db_path):
                        self._ensure_db_ready()
                        touch = path not in ("/api/session", "/api/rates")
                        sid, is_new = self._resolve_session(touch_db=touch)
                        csrf = generate_csrf_token(sid)
                        self._handle_get(parsed, path, sid, is_new, csrf)
                except Exception:
                    self._last_status = 500
                    _LOG.exception("Unhandled error on GET %s", path, extra={"method": "GET", "path": path, "status": 500, "event": "http.error"})
                    self._send_json(500, {"error": "Internal server error."}, sid, is_new)
                finally:
                    self._emit_request_log("GET", path, t0)

    def _handle_get(self, parsed: Any, path: str, sid: str, is_new: bool, csrf: str) -> None:
        if path == "/auth/google/start":
            self._google_start(sid, is_new, parse_qs(parsed.query))
            return
        if path == "/auth/google/callback":
            self._google_callback(parse_qs(parsed.query), sid, is_new)
            return

        # Static assets & SEO files
        if path == "/favicon.svg":
            self._send_bytes(200, "image/svg+xml", FAVICON_SVG.encode("utf-8"))
            return
        if path == "/favicon-32x32.png" or path == "/favicon.ico":
            self._send_bytes(200, "image/png", get_favicon_32_png())
            return
        if path == "/apple-touch-icon.png":
            self._send_bytes(200, "image/png", get_apple_touch_png())
            return
        if path == "/og-image.png":
            self._send_bytes(200, "image/png", get_og_image_png())
            return
        if path == "/robots.txt":
            txt = "User-agent: *\nAllow: /\nDisallow: /api/\nSitemap: /sitemap.xml\n"
            self._send_bytes(200, "text/plain; charset=utf-8", txt.encode("utf-8"), cache="public, max-age=3600")
            return
        if path == "/sitemap.xml":
            xml = (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                "  <url><loc>/</loc><priority>1.0</priority></url>\n"
                "  <url><loc>/portfolio</loc><priority>0.9</priority></url>\n"
                "  <url><loc>/equity</loc><priority>0.7</priority></url>\n"
                "  <url><loc>/rates</loc><priority>0.9</priority></url>\n"
                "  <url><loc>/account</loc><priority>0.7</priority></url>\n"
                "  <url><loc>/privacy</loc><priority>0.5</priority></url>\n"
                "  <url><loc>/terms</loc><priority>0.5</priority></url>\n"
                "</urlset>\n"
            )
            self._send_bytes(200, "application/xml; charset=utf-8", xml.encode("utf-8"), cache="public, max-age=3600")
            return

        if path.startswith("/static/"):
            rel = path[len("/static/") :]
            target = (STATIC_DIR / rel).resolve()
            if not target.is_relative_to(STATIC_DIR.resolve()) or not target.is_file():
                self._send_html(404, render_404_page(csrf, path), sid, is_new)
                return
            ctype, _ = mimetypes.guess_type(str(target))
            self._send_bytes(200, ctype or "application/octet-stream", target.read_bytes(), cache="no-store, no-cache, must-revalidate")
            return

        # HTML Pages
        if path == "/":
            self._send_html(200, render_home_page(csrf), sid, is_new)
            return
        if path == "/plan":
            from app.pages import render_plan_wizard_page
            self._send_html(200, render_plan_wizard_page(csrf), sid, is_new)
            return
        if path == "/portfolio":
            self._send_html(200, render_portfolio_page(csrf), sid, is_new)
            return
        if path == "/equity":
            from app.pages import render_equity_page
            self._send_html(200, render_equity_page(csrf), sid, is_new)
            return
        if path == "/rates":
            self._send_html(200, render_rates_page(csrf), sid, is_new)
            return
        if path == "/account":
            self._send_html(200, render_account_page(csrf), sid, is_new)
            return
        if path == "/privacy":
            self._send_html(200, render_privacy_page(csrf), sid, is_new)
            return
        if path == "/terms":
            self._send_html(200, render_terms_page(csrf), sid, is_new)
            return
        if path == "/thank-you":
            qs = parse_qs(parsed.query)
            raw_reason = qs.get("reason", ["feedback"])[0]
            reason = raw_reason if raw_reason in ("alert", "feedback") else "feedback"
            self._send_html(200, render_thank_you_page(csrf, reason), sid, is_new)
            return

        # API GET Endpoints
        if path == "/api/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "service": "VaultStep",
                    "storage": "turso" if is_turso_active(self.db_path) else "sqlite",
                    "telemetry": otel_status(),
                },
                sid,
                is_new,
            )
            return
        if path == "/api/session":
            import os
            pending_user, _promoted = get_pending_identity(sid, self.db_path)
            bundle = get_session_bundle(sid, self.db_path)
            portfolio_info = enrich_portfolio(bundle["deposits"], db_path=self.db_path)
            notifs = bundle["notifications"]
            notif_pg = bundle["notifications_pagination"]
            if bundle["current_user"] and portfolio_info["maturity_alerts"]:
                dispatched = sync_maturity_notifications_for_owner(
                    bundle["owner_key"],
                    portfolio_info["maturity_alerts"],
                    db_path=self.db_path,
                    user=bundle["current_user"],
                )
                if dispatched:
                    notifs, notif_pg = list_user_notifications_paginated(
                        bundle["owner_key"], page=1, page_size=8, db_path=self.db_path
                    )
            self._send_json(
                200,
                {
                    "csrf_token": csrf,
                    "current_user": bundle["current_user"],
                    "pending_user": (
                        None if bundle["current_user"] or not pending_user else {
                            k: pending_user[k]
                            for k in ("display_name", "email", "status", "role", "language", "tax_slab", "is_senior")
                        }
                    ),
                    "google_enabled": google_auth.is_configured(),
                    "approval_required": get_approval_required(self.db_path),
                    "mfa_policy": get_mfa_policy(self.db_path),
                    "idle_timeout_seconds": max(60, int(os.environ.get("VAULTSTEP_IDLE_TIMEOUT_SECONDS", "900"))),
                    "has_admin": bundle["has_admin"],
                    "has_superadmin": bundle["has_superadmin"],
                    "consent_analytics": bundle["consent_analytics"],
                    "preferences": bundle["preferences"],
                    "history": bundle["history"],
                    "alerts": bundle["alerts"],
                    "maturity_alerts": portfolio_info["maturity_alerts"],
                    "portfolio_summary": portfolio_info["summary"],
                    "notifications": notifs,
                    "notifications_pagination": notif_pg,
                    "feedback_history": bundle["feedback_history"],
                    "global_feedback_stats": bundle["global_feedback_stats"],
                },
                sid,
                is_new,
            )
            return
        if path == "/api/portfolio":
            qs = parse_qs(parsed.query)
            policy = qs.get("policy", ["RATE_CUT_EXPECTED"])[0]
            lang = qs.get("lang", ["en"])[0]
            page = self._parse_int_arg(qs, "page", 1, 1, 500)
            page_size = self._parse_int_arg(qs, "page_size", 6, 1, 50)
            owner_key, current_user = resolve_owner_key(sid, self.db_path)
            deposits = list_user_deposits(owner_key, self.db_path)
            enriched = enrich_portfolio(deposits, policy_stance=policy, lang=lang, db_path=self.db_path)
            if current_user and enriched["maturity_alerts"]:
                sync_maturity_notifications_for_owner(
                    owner_key, enriched["maturity_alerts"], db_path=self.db_path, user=current_user
                )
            paged_deps, pg_meta = paginate_list(enriched["deposits"], page=page, page_size=page_size)
            enriched["deposits"] = paged_deps
            enriched["pagination"] = pg_meta
            self._send_json(200, {"portfolio": enriched}, sid, is_new)
            return
        if path == "/api/equity":
            qs = parse_qs(parsed.query)
            goal = sanitize_text(qs.get("goal", [""])[0], max_len=240)
            try:
                slab = float(qs.get("tax_slab", ["20"])[0])
            except (TypeError, ValueError):
                slab = 20.0
            owner_key, _ = resolve_owner_key(sid, self.db_path)
            holdings = list_equity_holdings(owner_key, self.db_path)
            deposits = list_user_deposits(owner_key, self.db_path)
            analysis = analyze_equity_wealth_bridge(holdings, deposits, tax_slab_pct=slab, goal_prompt=goal)
            self._send_json(200, {"analysis": analysis}, sid, is_new)
            return
        if path == "/api/notifications":
            qs = parse_qs(parsed.query)
            page = self._parse_int_arg(qs, "page", 1, 1, 500)
            page_size = self._parse_int_arg(qs, "page_size", 8, 1, 50)
            owner_key, _ = resolve_owner_key(sid, self.db_path)
            items, pg_meta = list_user_notifications_paginated(
                owner_key, page=page, page_size=page_size, db_path=self.db_path
            )
            self._send_json(200, {"notifications": items, "pagination": pg_meta}, sid, is_new)
            return
        if path == "/api/rates":
            qs = parse_qs(parsed.query)
            tier = qs.get("tier", [None])[0]
            page = self._parse_int_arg(qs, "page", 1, 1, 500)
            page_size = self._parse_int_arg(qs, "page_size", 12, 1, 100)
            all_rates = get_all_rates(tier=tier, db_path=self.db_path)
            paged_rates, pg_meta = paginate_list(all_rates, page=page, page_size=page_size)
            self._send_json(200, {"rates": paged_rates, "pagination": pg_meta}, sid, is_new)
            return
        if path == "/api/admin/users":
            if not self._check_admin_rate_limit(sid):
                return
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user or not has_permission(current_user["role"], "users.view_directory"):
                self._send_json(403, {"error": "Admin role required."}, sid, is_new)
                return
            qs = parse_qs(parsed.query)
            page = self._parse_int_arg(qs, "page", 1, 1, 500)
            page_size = self._parse_int_arg(qs, "page_size", 10, 1, 50)
            payload = admin_list_users(page=page, page_size=page_size, db_path=self.db_path)
            # admin_invite_code removed from API responses
            self._send_json(200, payload, sid, is_new)
            return
        if path == "/api/superadmin/dashboard":
            if not self._check_admin_rate_limit(sid):
                return
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user or not has_permission(current_user["role"], "dashboard.view"):
                _LOG.warning(
                    "Permission denied dashboard.view signed_in=%s role=%s", bool(current_user),
                    current_user["role"] if current_user else "-", extra={"event": "authz.denied", "status": 403},
                )
                self._send_json(403, {"error": "SuperAdmin role required." if current_user else "Your session has ended. Please sign in again."}, sid, is_new)
                return
            qs = parse_qs(parsed.query)
            user_page = self._parse_int_arg(qs, "user_page", 1, 1, 500)
            recent_page = self._parse_int_arg(qs, "recent_page", 1, 1, 500)
            page_size = self._parse_int_arg(qs, "page_size", 8, 1, 50)
            dash = superadmin_activity_dashboard(
                user_page=user_page, recent_page=recent_page, page_size=page_size, db_path=self.db_path
            )
            self._send_json(200, dash, sid, is_new)
            return

        # Custom 404 for unknown routes
        self._send_html(404, render_404_page(csrf, path), sid, is_new)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        trace_id, parent_span_id = parse_traceparent(self.headers.get("Traceparent"))
        t0 = time.perf_counter()
        self._last_status = 200
        with quiet_logs(getattr(self.server, "quiet", False)):
            with start_span("http.request", {"method": "POST", "path": path}, trace_id=trace_id, parent_span_id=parent_span_id):
                sid: str | None = None
                is_new = False
                try:
                    with connection_scope(self.db_path):
                        self._ensure_db_ready()
                        sid, is_new = self._resolve_session()
                        self._handle_post(path, sid, is_new)
                except Exception:
                    self._last_status = 500
                    _LOG.exception("Unhandled error on POST %s", path, extra={"method": "POST", "path": path, "status": 500, "event": "http.error"})
                    self._send_json(500, {"error": "Internal server error."}, sid, is_new)
                finally:
                    self._emit_request_log("POST", path, t0)

    def _handle_post(self, path: str, sid: str, is_new: bool) -> None:

        if not self._check_rate_limit(sid):
            return
        if not self._require_same_origin(sid):
            return
        if not self._require_csrf(sid):
            return

        try:
            max_body = MAX_EQUITY_BODY_BYTES if path == "/api/equity/upload" else MAX_JSON_BODY_BYTES
            data = self._read_json_body(max_bytes=max_body) if path != "/api/session/reset" else {}
        except ValidationError as exc:
            self._send_json(400, {"error": exc.message, "field_errors": exc.field_errors}, sid, is_new)
            return

        if path == "/api/plan/feasibility":
            try:
                clean = validate_lump_sum_payload(data)
            except ValidationError as exc:
                self._send_json(422, {"error": str(exc), "field_errors": exc.field_errors}, sid, is_new)
                return
            strategy = plan_lump_sum_strategy(clean, {})
            self._send_json(200, {"feasibility": strategy["feasibility"]}, sid, is_new)
            return

        if path == "/api/plan/lump-sum":
            try:
                clean = validate_lump_sum_payload(data)
            except ValidationError as exc:
                self._send_json(422, {"error": exc.message, "field_errors": exc.field_errors}, sid, is_new)
                return
            owner_key, prefs = get_preferences_with_owner(sid, self.db_path)
            strategy = plan_lump_sum_strategy(clean, prefs, db_path=self.db_path)
            strategy["narrative"] = generate_strategy_narrative(strategy, prefs)
            _, strategy_id = save_plan_interaction(
                sid, "lump_sum", "", clean, clean["policy_stance"], strategy, db_path=self.db_path, owner_key=owner_key
            )
            strategy["strategy_id"] = strategy_id
            history_item = {"mode": "lump_sum", "prompt_text": "", "input_payload": clean, "policy_stance": clean["policy_stance"]}
            self._send_json(200, {"strategy": strategy, "preferences": prefs, "history_item": history_item}, sid, is_new)
            return

        if path == "/api/plan/monthly-goals":
            try:
                clean = validate_monthly_goals_payload(data)
            except ValidationError as exc:
                self._send_json(422, {"error": exc.message, "field_errors": exc.field_errors}, sid, is_new)
                return
            owner_key, prefs = get_preferences_with_owner(sid, self.db_path)
            strategy = plan_monthly_goals_strategy(clean, prefs, db_path=self.db_path)
            strategy["narrative"] = generate_strategy_narrative(strategy, prefs)
            _, strategy_id = save_plan_interaction(
                sid, "monthly_goals", "", clean, clean["policy_stance"], strategy, db_path=self.db_path, owner_key=owner_key
            )
            strategy["strategy_id"] = strategy_id
            history_item = {"mode": "monthly_goals", "prompt_text": "", "input_payload": clean, "policy_stance": clean["policy_stance"]}
            self._send_json(200, {"strategy": strategy, "preferences": prefs, "history_item": history_item}, sid, is_new)
            return

        if path in ("/api/plan/natural", "/api/plan/understand"):
            prompt = sanitize_text(data.get("prompt", ""), max_len=350)
            if len(prompt) < 6:
                self._send_json(
                    422,
                    {"error": "Enter a short financial goal (at least 6 characters).", "field_errors": {"prompt": "Prompt too short."}},
                    sid,
                    is_new,
                )
                return
            if contains_sensitive_indian_id(prompt):
                self._send_json(
                    422,
                    {"error": "Do not enter PAN or Aadhaar numbers in financial goals (DPDP Act 2023).", "field_errors": {"prompt": "Sensitive KYC identifier rejected."}},
                    sid,
                    is_new,
                )
                return
            guard_code = check_planner_prompt(prompt)
            if guard_code:
                _LOG.info("Planner prompt refused code=%s", guard_code, extra={"path": path, "status": 422, "event": "planner_guard"})
                self._send_json(
                    422,
                    {"error": GUARD_MESSAGES[guard_code], "code": guard_code, "field_errors": {"prompt": GUARD_MESSAGES[guard_code]}},
                    sid,
                    is_new,
                )
                return
            if path == "/api/plan/understand":
                self._send_json(200, understand_natural_goal(prompt), sid, is_new)
                return
            parsed_goal = parse_natural_language_goal(prompt)
            if isinstance(data.get("selected_banks"), list):
                parsed_goal["payload"]["selected_banks"] = data["selected_banks"]
            if data.get("lang") in ("en", "hi", "kn"):
                parsed_goal["payload"]["lang"] = data["lang"]
            owner_key, prefs = get_preferences_with_owner(sid, self.db_path)
            if parsed_goal["mode"] == "monthly_goals":
                clean = validate_monthly_goals_payload(parsed_goal["payload"])
                strategy = plan_monthly_goals_strategy(clean, prefs, db_path=self.db_path)
                strategy["narrative"] = generate_strategy_narrative(strategy, prefs)
            else:
                clean = validate_lump_sum_payload(parsed_goal["payload"])
                strategy = plan_lump_sum_strategy(clean, prefs, db_path=self.db_path)
                strategy["narrative"] = generate_strategy_narrative(
                    strategy, prefs, goal_context=parsed_goal["payload"].get("goal_context", "")
                )
            _, strategy_id = save_plan_interaction(
                sid, parsed_goal["mode"], prompt, clean, clean["policy_stance"], strategy, db_path=self.db_path, owner_key=owner_key
            )
            strategy["strategy_id"] = strategy_id
            history_item = {"mode": parsed_goal["mode"], "prompt_text": prompt, "input_payload": clean, "policy_stance": clean["policy_stance"]}
            self._send_json(
                200,
                {"parsed_mode": parsed_goal["mode"], "parsed_input": clean, "strategy": strategy, "preferences": prefs, "history_item": history_item},
                sid,
                is_new,
            )
            return

        if path == "/api/alerts":
            bank_id = sanitize_text(data.get("bank_id", ""), max_len=30).lower()
            direction = sanitize_text(data.get("direction", "ABOVE_OR_EQUAL"), max_len=30)
            try:
                target_rate = round(float(data.get("target_rate", 0)), 2)
            except (TypeError, ValueError):
                target_rate = -1.0
            valid_banks = {r["bank_id"]: r["bank_name"] for r in get_all_rates(db_path=self.db_path)}
            if bank_id not in valid_banks or direction not in ("ABOVE_OR_EQUAL", "BELOW_OR_EQUAL") or not (3.0 <= target_rate <= 12.0):
                self._send_json(
                    422,
                    {"error": "Provide a valid bank, direction, and target rate (3%–12%)."},
                    sid,
                    is_new,
                )
                return
            alert_id = save_rate_alert(sid, bank_id, valid_banks[bank_id], direction, target_rate, db_path=self.db_path)
            self._send_json(201, {"alert_id": alert_id, "alerts": get_rate_alerts(sid, db_path=self.db_path)}, sid, is_new)
            return

        if path == "/api/rates/simulate":
            bank_id = sanitize_text(data.get("bank_id", ""), max_len=30).lower()
            try:
                delta_bps = int(data.get("delta_bps", 0))
            except (TypeError, ValueError):
                delta_bps = 0
            if delta_bps < -200 or delta_bps > 200 or delta_bps == 0:
                self._send_json(422, {"error": "delta_bps must be non-zero between -200 and +200."}, sid, is_new)
                return
            try:
                # Public what-if: must never persist rates or notify anyone.
                result = simulate_rate_change(bank_id, delta_bps, db_path=self.db_path, dry_run=True)
            except ValueError as exc:
                self._send_json(404, {"error": str(exc)}, sid, is_new)
                return
            result.pop("triggered_alerts", None)
            self._send_json(200, {"simulation": result, "alerts": get_rate_alerts(sid, db_path=self.db_path)}, sid, is_new)
            return

        if path == "/api/feedback":
            rating = sanitize_text(data.get("rating", ""), max_len=20)
            widget_area = sanitize_text(data.get("widget_area", "strategy_card"), max_len=40)
            reason_tag = sanitize_text(data.get("reason_tag", ""), max_len=50)
            comment = sanitize_text(data.get("comment", ""), max_len=300)
            strategy_id = data.get("strategy_id")
            if contains_sensitive_indian_id(comment):
                self._send_json(422, {"error": "Do not enter PAN or Aadhaar numbers in comments (DPDP Act 2023)."}, sid, is_new)
                return
            if rating not in ("helpful", "adjust"):
                self._send_json(422, {"error": "Rating must be 'helpful' or 'adjust'."}, sid, is_new)
                return
            try:
                strat_id_int = int(strategy_id) if strategy_id is not None else None
            except (TypeError, ValueError):
                strat_id_int = None

            fb_id = save_feedback(sid, strat_id_int, widget_area, rating, reason_tag, comment, db_path=self.db_path)
            learning = apply_feedback_learning(sid, rating, reason_tag, comment, db_path=self.db_path)
            self._send_json(
                201,
                {
                    "feedback_id": fb_id,
                    "learning": learning,
                    "global_feedback_stats": get_global_feedback_stats(self.db_path),
                },
                sid,
                is_new,
            )
            return

        if path == "/api/consent":
            consent = bool(data.get("consent_analytics", False))
            set_analytics_consent(sid, consent, db_path=self.db_path)
            self._send_json(200, {"consent_analytics": consent}, sid, is_new)
            return

        if path == "/api/analytics":
            event_name = sanitize_text(data.get("event_name", ""), max_len=50)
            page_path = sanitize_text(data.get("page_path", "/"), max_len=80)
            recorded = log_analytics_event(sid, event_name, page_path, db_path=self.db_path)
            self._send_json(200, {"recorded": recorded}, sid, is_new)
            return

        if path == "/api/session/reset":
            reset_session_data(sid, db_path=self.db_path)
            self._send_json(200, {"reset": True}, sid, is_new)
            return

        if path == "/api/auth/register":
            if google_auth.is_configured():
                self._send_json(410, {"error": "Password sign-in has been retired. Continue with Google.", "code": "password_retired"}, sid, is_new)
                return
            client_ip = self._client_ip()
            ok_auth, retry_after = self.auth_rate_limiter.allow(f"auth-reg:{client_ip}")
            if not ok_auth:
                self._send_json(429, {"error": f"Too many auth attempts. Retry in {retry_after}s."}, sid, is_new)
                return
            admin_cnt, super_cnt = get_admin_and_superadmin_counts(self.db_path)
            bootstrap_open = admin_cnt == 0
            can_claim_super = super_cnt == 0
            try:
                clean = validate_register_payload(
                    data,
                    allow_admin_bootstrap=False,
                    allow_superadmin_with_invite=can_claim_super,
                )
            except ValidationError as exc:
                self._send_json(422, {"error": exc.message, "field_errors": exc.field_errors}, sid, is_new)
                return
            invite_ok = is_valid_admin_invite(data.get("admin_invite_code", ""))
            try:
                user, boot_err = create_user_with_bootstrap(
                    clean["username"],
                    clean["display_name"],
                    clean["role"],
                    hash_password(clean["password"]),
                    invite_ok=invite_ok,
                    email=clean["email"],
                    phone=clean["phone"],
                    notify_channel=clean["notify_channel"],
                    is_senior=clean["is_senior"],
                    db_path=self.db_path,
                )
            except sqlite3.IntegrityError:
                self._send_json(409, {"error": "Username already exists. Please sign in or pick another."}, sid, is_new)
                return
            if boot_err or not user:
                self._send_json(422, {"error": boot_err or "Registration blocked."}, sid, is_new)
                return
            new_sid = attach_user_to_session(sid, int(user["id"]), db_path=self.db_path)
            _LOG.info("User registered role=%s", user["role"], extra={"event": "auth.register", "status": 201})
            owner_key = f"user:{user['id']}"
            user_deps = list_user_deposits(owner_key, self.db_path)
            if user_deps:
                portfolio_info = enrich_portfolio(user_deps, db_path=self.db_path)
                sync_maturity_notifications_for_owner(
                    owner_key, portfolio_info["maturity_alerts"], db_path=self.db_path, user=user
                )
            self._send_json(201, {"user": user, "csrf_token": generate_csrf_token(new_sid)}, new_sid, True)
            return

        if path == "/api/auth/login":
            if google_auth.is_configured():
                self._send_json(410, {"error": "Password sign-in has been retired. Continue with Google.", "code": "password_retired"}, sid, is_new)
                return
            client_ip = self._client_ip()
            try:
                clean = validate_login_payload(data)
            except ValidationError as exc:
                self._send_json(422, {"error": exc.message, "field_errors": exc.field_errors}, sid, is_new)
                return
            ok_ip, retry_ip = self.auth_rate_limiter.allow(f"auth-ip:{client_ip}")
            ok_user, retry_usr = self.auth_rate_limiter.allow(f"auth-usr:{clean['username']}")
            if not ok_ip or not ok_user:
                self._send_json(429, {"error": f"Too many login attempts. Retry in {max(retry_ip, retry_usr)}s."}, sid, is_new)
                return
            user_row = get_user_by_username(clean["username"], db_path=self.db_path)
            stored_hash = user_row["password_hash"] if user_row else DUMMY_PBKDF2_HASH
            if not verify_password(clean["password"], stored_hash) or not user_row or user_row.get("status", "ACTIVE") != "ACTIVE":
                _LOG.warning("Authentication failed for login attempt", extra={"event": "auth.login_failed", "status": 401})
                self._send_json(401, {"error": "Invalid username or password."}, sid, is_new)
                return
            mfa_policy = get_mfa_policy(self.db_path)
            user_mfa_on = bool(user_row.get("mfa_enabled")) and mfa_policy != "off"
            if user_mfa_on and user_row.get("totp_secret"):
                totp_code = str(data.get("totp_code", "")).strip()
                if not totp_code:
                    self._send_json(200, {"mfa_required": True, "username": user_row["username"]}, sid, is_new)
                    return
                from app.security import verify_totp_code
                if not verify_totp_code(user_row["totp_secret"], totp_code):
                    self._send_json(401, {"error": "Invalid 6-digit authenticator code."}, sid, is_new)
                    return
            new_sid = attach_user_to_session(sid, int(user_row["id"]), db_path=self.db_path)
            _LOG.info("User authenticated role=%s", user_row["role"], extra={"event": "auth.login", "status": 200})
            safe_user = {
                k: user_row[k]
                for k in ("id", "username", "display_name", "role", "email", "phone", "notify_channel", "mfa_enabled", "created_at")
            }
            self._send_json(
                200,
                {
                    "user": safe_user,
                    "csrf_token": generate_csrf_token(new_sid),
                    "mfa_setup_required": mfa_policy == "required" and not bool(user_row.get("mfa_enabled")),
                },
                new_sid,
                True,
            )
            return

        if path == "/api/auth/mfa/setup":
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user:
                self._send_json(401, {"error": "Sign in to configure MFA."}, sid, is_new)
                return
            mfa_state = get_user_mfa_state(int(current_user["id"]), db_path=self.db_path)
            if mfa_state and mfa_state.get("mfa_enabled"):
                self._send_json(409, {"error": "MFA is already enabled. Disable it first to re-enroll."}, sid, is_new)
                return
            from app.security import build_totp_uri, generate_totp_secret
            secret = generate_totp_secret()
            set_user_totp_secret(int(current_user["id"]), secret, db_path=self.db_path)
            self._send_json(200, {"secret": secret, "otpauth_uri": build_totp_uri(secret, current_user["username"])}, sid, is_new)
            return

        if path == "/api/auth/mfa/verify-setup":
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user:
                self._send_json(401, {"error": "Sign in to verify MFA."}, sid, is_new)
                return
            ok_ip, retry_ip = self.auth_rate_limiter.allow(f"mfa-verify:{client_ip}:{current_user['id']}")
            if not ok_ip:
                self._send_json(429, {"error": f"Too many verification attempts. Retry in {retry_ip}s."}, sid, is_new)
                return
            from app.security import verify_totp_code
            mfa_state = get_user_mfa_state(int(current_user["id"]), db_path=self.db_path)
            totp_code = str(data.get("totp_code", "")).strip()
            if not mfa_state.get("totp_secret") or not verify_totp_code(mfa_state["totp_secret"], totp_code):
                self._send_json(422, {"error": "Invalid 6-digit authenticator code."}, sid, is_new)
                return
            set_user_mfa_enabled(int(current_user["id"]), True, db_path=self.db_path)
            self._send_json(200, {"mfa_enabled": True}, sid, is_new)
            return

        if path == "/api/auth/mfa/disable":
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user:
                self._send_json(401, {"error": "Sign in to manage MFA."}, sid, is_new)
                return
            if get_mfa_policy(self.db_path) == "required" and current_user["role"] != "superadmin":
                self._send_json(403, {"error": "SuperAdmin requires MFA for all accounts."}, sid, is_new)
                return
            mfa_state = get_user_mfa_state(int(current_user["id"]), db_path=self.db_path)
            if mfa_state and mfa_state.get("mfa_enabled") and mfa_state.get("totp_secret"):
                totp_code = str(data.get("totp_code", "")).strip()
                from app.security import verify_totp_code
                if not verify_totp_code(mfa_state["totp_secret"], totp_code):
                    self._send_json(422, {"error": "Enter your current 6-digit authenticator code to disable MFA."}, sid, is_new)
                    return
            set_user_mfa_enabled(int(current_user["id"]), False, db_path=self.db_path)
            set_user_totp_secret(int(current_user["id"]), "", db_path=self.db_path)
            self._send_json(200, {"mfa_enabled": False}, sid, is_new)
            return

        if path == "/api/superadmin/mfa-policy":
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user or current_user["role"] != "superadmin":
                self._send_json(403, {"error": "SuperAdmin role required."}, sid, is_new)
                return
            try:
                policy = set_mfa_policy(str(data.get("mfa_policy", "off")), db_path=self.db_path)
            except ValueError as exc:
                self._send_json(422, {"error": str(exc)}, sid, is_new)
                return
            self._send_json(200, {"mfa_policy": policy}, sid, is_new)
            return

        if path == "/api/auth/passkey/list":
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user:
                self._send_json(401, {"error": "Sign in to view passkeys."}, sid, is_new)
                return
            rows = get_user_passkeys(int(current_user["id"]), db_path=self.db_path)
            self._send_json(
                200,
                {"passkeys": [{"id": r["id"], "label": r["label"], "created_at": r["created_at"]} for r in rows]},
                sid,
                is_new,
            )
            return

        if path == "/api/auth/passkey/register-options":
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user:
                self._send_json(401, {"error": "Sign in to register a passkey."}, sid, is_new)
                return
            from webauthn import generate_registration_options, options_to_json
            from webauthn.helpers import bytes_to_base64url
            from webauthn.helpers.structs import AuthenticatorSelectionCriteria, UserVerificationRequirement

            host = (self.headers.get("Host") or "localhost").split(":")[0]
            existing = get_user_passkeys(int(current_user["id"]), db_path=self.db_path)
            options = generate_registration_options(
                rp_id=host,
                rp_name="VaultStep",
                user_id=str(current_user["id"]).encode("utf-8"),
                user_name=current_user["username"],
                user_display_name=current_user.get("display_name") or current_user["username"],
                authenticator_selection=AuthenticatorSelectionCriteria(
                    user_verification=UserVerificationRequirement.PREFERRED,
                ),
            )
            save_webauthn_challenge(sid, bytes_to_base64url(options.challenge), int(current_user["id"]), db_path=self.db_path)
            opts_dict = json.loads(options_to_json(options))
            opts_dict["excludeCredentials"] = [
                {"id": p["credential_id"], "type": "public-key"} for p in existing
            ]
            self._send_json(200, {"options": opts_dict}, sid, is_new)
            return

        if path == "/api/auth/passkey/register-verify":
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user:
                self._send_json(401, {"error": "Sign in to verify passkey."}, sid, is_new)
                return
            chal = pop_webauthn_challenge(sid, db_path=self.db_path)
            if not chal or chal[1] != int(current_user["id"]):
                self._send_json(400, {"error": "Passkey registration challenge expired or missing."}, sid, is_new)
                return
            from webauthn import verify_registration_response
            from webauthn.helpers import base64url_to_bytes, bytes_to_base64url

            host = (self.headers.get("Host") or "localhost").split(":")[0]
            origin = self.headers.get("Origin") or f"{'https' if self._is_https() else 'http'}://{self.headers.get('Host') or 'localhost'}"
            try:
                verification = verify_registration_response(
                    credential=data.get("credential"),
                    expected_challenge=base64url_to_bytes(chal[0]),
                    expected_rp_id=host,
                    expected_origin=origin,
                )
            except Exception as exc:
                self._send_json(422, {"error": f"Passkey verification failed: {exc}"}, sid, is_new)
                return
            label = sanitize_text(data.get("label") or "Device Passkey", max_len=60) or "Device Passkey"
            save_user_passkey(
                user_id=int(current_user["id"]),
                credential_id=bytes_to_base64url(verification.credential_id),
                public_key=bytes_to_base64url(verification.credential_public_key),
                sign_count=verification.sign_count,
                label=label,
                db_path=self.db_path,
            )
            self._send_json(200, {"registered": True, "label": label}, sid, is_new)
            return

        if path == "/api/auth/passkey/login-options":
            ok_ip, retry_ip = self.auth_rate_limiter.allow(f"passkey-opt:{client_ip}")
            if not ok_ip:
                self._send_json(429, {"error": f"Too many attempts. Retry in {retry_ip}s."}, sid, is_new)
                return
            from webauthn import generate_authentication_options, options_to_json
            from webauthn.helpers import bytes_to_base64url
            from webauthn.helpers.structs import UserVerificationRequirement

            host = (self.headers.get("Host") or "localhost").split(":")[0]
            options = generate_authentication_options(
                rp_id=host,
                user_verification=UserVerificationRequirement.PREFERRED,
            )
            save_webauthn_challenge(sid, bytes_to_base64url(options.challenge), None, db_path=self.db_path)
            self._send_json(200, {"options": json.loads(options_to_json(options))}, sid, is_new)
            return

        if path == "/api/auth/passkey/login-verify":
            if google_auth.is_configured():
                self._send_json(410, {"error": "Password sign-in has been retired. Continue with Google.", "code": "password_retired"}, sid, is_new)
                return
            ok_ip, retry_ip = self.auth_rate_limiter.allow(f"passkey-login:{client_ip}")
            if not ok_ip:
                self._send_json(429, {"error": f"Too many attempts. Retry in {retry_ip}s."}, sid, is_new)
                return
            chal = pop_webauthn_challenge(sid, db_path=self.db_path)
            if not chal:
                self._send_json(400, {"error": "Passkey login challenge expired or missing."}, sid, is_new)
                return
            cred = data.get("credential") or {}
            cred_id = str(cred.get("id") or "").strip()
            passkey_row = get_passkey_by_credential_id(cred_id, db_path=self.db_path)
            if not passkey_row:
                self._send_json(401, {"error": "Unknown passkey credential."}, sid, is_new)
                return
            from webauthn import verify_authentication_response
            from webauthn.helpers import base64url_to_bytes

            host = (self.headers.get("Host") or "localhost").split(":")[0]
            origin = self.headers.get("Origin") or f"{'https' if self._is_https() else 'http'}://{self.headers.get('Host') or 'localhost'}"
            try:
                verification = verify_authentication_response(
                    credential=cred,
                    expected_challenge=base64url_to_bytes(chal[0]),
                    expected_rp_id=host,
                    expected_origin=origin,
                    credential_public_key=base64url_to_bytes(passkey_row["public_key"]),
                    credential_current_sign_count=int(passkey_row["sign_count"]),
                )
            except Exception as exc:
                self._send_json(401, {"error": f"Passkey authentication failed: {exc}"}, sid, is_new)
                return
            update_passkey_sign_count(cred_id, verification.new_sign_count, db_path=self.db_path)
            with get_connection(self.db_path) as conn:
                urow = conn.execute(
                    "SELECT id, username, display_name, role, email, phone, notify_channel, is_senior, mfa_enabled, status, created_at FROM users WHERE id = ?",
                    (int(passkey_row["user_id"]),),
                ).fetchone()
            if not urow or urow["status"] != "ACTIVE":
                self._send_json(401, {"error": "Account not found."}, sid, is_new)
                return
            user_dict = dict(urow)
            new_sid = attach_user_to_session(sid, int(user_dict["id"]), db_path=self.db_path)
            _LOG.info("User authenticated via passkey role=%s", user_dict["role"], extra={"event": "auth.login_passkey", "status": 200})
            self._send_json(200, {"user": user_dict, "csrf_token": generate_csrf_token(new_sid)}, new_sid, True)
            return

        if path == "/api/auth/passkey/delete":
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user:
                self._send_json(401, {"error": "Sign in to manage passkeys."}, sid, is_new)
                return
            deleted = delete_user_passkey(int(current_user["id"]), int(data.get("id") or 0), db_path=self.db_path)
            self._send_json(200, {"deleted": deleted}, sid, is_new)
            return

        if path == "/api/account/consent":
            pending_user, _ = get_pending_identity(sid, self.db_path)
            if not pending_user:
                self._send_json(401, {"error": "Sign in with Google first."}, sid, is_new)
                return
            if pending_user["status"] != "PENDING_CONSENT":
                self._send_json(409, {"error": "This step is already complete.", "status": pending_user["status"]}, sid, is_new)
                return
            try:
                clean = validate_consent_payload(data)
            except ValidationError as exc:
                self._send_json(422, {"error": exc.message, "field_errors": exc.field_errors}, sid, is_new)
                return
            updated = complete_consent_and_profile(
                int(pending_user["id"]), clean["display_name"], clean["language"], clean["tax_slab"],
                clean["is_senior"], clean["phone"], get_approval_required(self.db_path), db_path=self.db_path,
            )
            if not updated:
                self._send_json(503, {"error": "New sign-ups are temporarily full. Please try again later.", "code": "queue_full"}, sid, is_new)
                return
            if updated["status"] == "PENDING_APPROVAL":
                owner_mail = google_auth.superadmin_email()
                if owner_mail:
                    self._notify_email(
                        owner_mail,
                        "VaultStep: a new sign-up is waiting for your approval",
                        f"{updated['display_name']} ({updated['email']}) has signed up and accepted the privacy notice.\n"
                        f"Review and approve or decline in the Admin tab after signing in: {google_auth.public_base_url()}/account",
                    )
            else:
                get_pending_identity(sid, self.db_path)  # promotes this session to a normal signed-in one
            self._send_json(200, {"status": updated["status"]}, sid, is_new)
            return

        if path == "/api/superadmin/users/decision":
            if not self._check_admin_rate_limit(sid):
                return
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user or not has_permission(current_user["role"], "users.approve"):
                self._send_json(403, {"error": "Only the SuperAdmin can approve sign-ups."}, sid, is_new)
                return
            approve = data.get("approve")
            try:
                target_id = int(data.get("user_id", 0))
            except (TypeError, ValueError):
                target_id = 0
            if not isinstance(approve, bool) or target_id <= 0:
                self._send_json(422, {"error": "user_id and approve (true/false) are required."}, sid, is_new)
                return
            decided = decide_user_approval(target_id, approve, int(current_user["id"]), db_path=self.db_path)
            if not decided:
                self._send_json(404, {"error": "No pending sign-up with that id."}, sid, is_new)
                return
            record_admin_audit(
                current_user, "users.approve" if approve else "users.decline", f"@{decided['username']}", "", db_path=self.db_path
            )
            if decided.get("email"):
                self._notify_email(
                    decided["email"],
                    "VaultStep: your sign-up was " + ("approved" if approve else "not approved"),
                    ("You can now sign in with Google at " + google_auth.public_base_url() + "/account and use all VaultStep features.")
                    if approve
                    else "Your VaultStep sign-up was not approved. You can still use the planner without signing in.",
                )
            self._send_json(200, {"status": decided["status"]}, sid, is_new)
            return

        if path == "/api/superadmin/users/suspend":
            if not self._check_admin_rate_limit(sid):
                return
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user or not has_permission(current_user["role"], "users.suspend"):
                self._send_json(403, {"error": "Only the SuperAdmin can suspend accounts."}, sid, is_new)
                return
            suspended = data.get("suspended")
            try:
                target_id = int(data.get("user_id", 0))
            except (TypeError, ValueError):
                target_id = 0
            if not isinstance(suspended, bool) or target_id <= 0:
                self._send_json(422, {"error": "user_id and suspended (true/false) are required."}, sid, is_new)
                return
            changed = set_user_suspended(target_id, suspended, db_path=self.db_path)
            if not changed:
                self._send_json(404, {"error": "That account cannot be changed."}, sid, is_new)
                return
            record_admin_audit(
                current_user, "users.suspend" if suspended else "users.reinstate", f"@{changed['username']}", "", db_path=self.db_path
            )
            self._send_json(200, {"status": changed["status"]}, sid, is_new)
            return

        if path == "/api/superadmin/settings/approval":
            if not self._check_admin_rate_limit(sid):
                return
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user or not has_permission(current_user["role"], "settings.approval_mode"):
                self._send_json(403, {"error": "Only the SuperAdmin can change this setting."}, sid, is_new)
                return
            required = data.get("required")
            if not isinstance(required, bool):
                self._send_json(422, {"error": "required must be true or false."}, sid, is_new)
                return
            set_approval_required(required, self.db_path)
            record_admin_audit(current_user, "settings.approval_mode", "approval", "on" if required else "off", db_path=self.db_path)
            self._send_json(200, {"approval_required": required}, sid, is_new)
            return

        if path == "/api/account/email/send-code":
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user:
                self._send_json(401, {"error": "Sign in to verify your email."}, sid, is_new)
                return
            email = str(current_user.get("email") or "").strip().lower()
            if not email:
                self._send_json(422, {"error": "Add an email address first."}, sid, is_new)
                return
            if int(current_user.get("email_verified") or 0):
                self._send_json(200, {"already_verified": True}, sid, is_new)
                return
            code, wait = create_email_verification(int(current_user["id"]), email, db_path=self.db_path)
            if code is None:
                self._send_json(429, {"error": f"Please wait {wait}s before asking for another code.", "retry_after": wait}, sid, is_new)
                return
            status, _msg = dispatch_via_channel(
                "EMAIL",
                email,
                "VaultStep email verification code",
                f"Your VaultStep verification code is {code}. It expires in {EMAIL_CODE_TTL_MIN} minutes. If you did not ask for this, ignore this email.",
            )
            if status != "SENT_LIVE":
                self._send_json(503, {"error": "Email delivery is not available right now. Please try again later.", "code": "email_unavailable"}, sid, is_new)
                return
            self._send_json(200, {"sent": True, "expires_minutes": EMAIL_CODE_TTL_MIN}, sid, is_new)
            return

        if path == "/api/account/email/verify":
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user:
                self._send_json(401, {"error": "Sign in to verify your email."}, sid, is_new)
                return
            code_in = sanitize_text(str(data.get("code", "")), max_len=12)
            if not re.fullmatch(r"\d{6}", code_in):
                self._send_json(422, {"error": "Enter the 6-digit code."}, sid, is_new)
                return
            result = check_email_verification(
                int(current_user["id"]), str(current_user.get("email") or ""), code_in, db_path=self.db_path
            )
            if result != "ok":
                msgs = {
                    "invalid": "That code is not correct.",
                    "expired": "That code has expired. Ask for a new one.",
                    "locked": "Too many wrong attempts. Ask for a new code.",
                }
                self._send_json(422 if result != "locked" else 429, {"error": msgs[result], "code": result}, sid, is_new)
                return
            self._send_json(200, {"verified": True}, sid, is_new)
            return

        if path == "/api/account/redeem-invite":
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user:
                self._send_json(401, {"error": "Sign in to use an invite."}, sid, is_new)
                return
            ok_rl, retry = self.auth_rate_limiter.allow(f"invite:{current_user['id']}")
            if not ok_rl:
                self._send_json(429, {"error": f"Too many attempts. Retry in {retry}s."}, sid, is_new)
                return
            token_in = sanitize_text(str(data.get("token", "")), max_len=80)
            result = redeem_admin_invite(int(current_user["id"]), token_in, db_path=self.db_path)
            if result == "ok":
                record_admin_audit(current_user, "invite.redeem", f"@{current_user['username']}", "USER -> ADMIN", db_path=self.db_path)
                _LOG.info("Admin invite redeemed", extra={"event": "admin.invite_redeem", "status": 200})
                self._send_json(200, {"promoted": True, "role": "ADMIN"}, sid, is_new)
                return
            record_admin_audit(current_user, "invite.redeem_failed", f"@{current_user['username']}", result, db_path=self.db_path)
            msgs = {
                "unverified": "Verify your email address first, then use the invite.",
                "not_user": "This account cannot use an admin invite.",
                "invalid": "This invite is not valid for your account, or it has expired.",
            }
            self._send_json(403 if result != "unverified" else 422, {"error": msgs.get(result, msgs["invalid"]), "code": result}, sid, is_new)
            return

        if path == "/api/superadmin/invites":
            if not self._check_admin_rate_limit(sid):
                return
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user or not has_permission(current_user["role"], "invites.manage"):
                self._send_json(403, {"error": "Only a SuperAdmin can invite admins."}, sid, is_new)
                return
            invite_email = sanitize_text(str(data.get("email", "")), max_len=120).strip().lower()
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", invite_email):
                self._send_json(422, {"error": "Enter a valid email address."}, sid, is_new)
                return
            token = create_admin_invite(invite_email, int(current_user["id"]), db_path=self.db_path)
            status, _msg = dispatch_via_channel(
                "EMAIL",
                invite_email,
                "VaultStep admin invite",
                f"You have been invited to be a VaultStep admin. Sign in, verify this email address on your Account page, "
                f"then enter this invite code under 'Have an admin invite?': {token}\nIt works once, only for this email address, and expires in {INVITE_TTL_HOURS} hours.",
            )
            if status != "SENT_LIVE":
                with get_connection(self.db_path) as conn:
                    conn.execute("UPDATE admin_invites SET revoked_at = ? WHERE email = ? AND used_at IS NULL AND revoked_at IS NULL", (utc_now_iso(), invite_email))
                self._send_json(503, {"error": "Email delivery is not available, so the invite was not created.", "code": "email_unavailable"}, sid, is_new)
                return
            record_admin_audit(current_user, "invite.create", invite_email, f"expires in {INVITE_TTL_HOURS}h", db_path=self.db_path)
            self._send_json(201, {"invited": invite_email, "expires_hours": INVITE_TTL_HOURS}, sid, is_new)
            return

        if path == "/api/superadmin/invites/revoke":
            if not self._check_admin_rate_limit(sid):
                return
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user or not has_permission(current_user["role"], "invites.manage"):
                self._send_json(403, {"error": "Only a SuperAdmin can revoke invites."}, sid, is_new)
                return
            try:
                inv_id = int(data.get("id", 0))
            except (TypeError, ValueError):
                inv_id = 0
            row = revoke_admin_invite(inv_id, db_path=self.db_path) if inv_id > 0 else None
            if not row:
                self._send_json(404, {"error": "Invite not found or already used."}, sid, is_new)
                return
            record_admin_audit(current_user, "invite.revoke", row["email"], "", db_path=self.db_path)
            self._send_json(200, {"revoked": True}, sid, is_new)
            return

        if path == "/api/account/profile":
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user:
                self._send_json(401, {"error": "Sign in to update your profile."}, sid, is_new)
                return
            if not isinstance(data.get("is_senior"), bool):
                self._send_json(422, {"error": "is_senior must be true or false."}, sid, is_new)
                return
            updated_user = update_user_senior_flag(int(current_user["id"]), data["is_senior"], db_path=self.db_path)
            self._send_json(200, {"user": updated_user}, sid, is_new)
            return

        if path == "/api/account/notifications":
            owner_key, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user:
                self._send_json(401, {"error": "Sign in to save notification contact preferences."}, sid, is_new)
                return
            try:
                clean = validate_notification_settings_payload(data)
            except ValidationError as exc:
                self._send_json(422, {"error": exc.message, "field_errors": exc.field_errors}, sid, is_new)
                return
            updated_user = update_user_notification_settings(
                int(current_user["id"]),
                clean["email"],
                clean["phone"],
                clean["notify_channel"],
                db_path=self.db_path,
            )
            portfolio_info = enrich_portfolio(list_user_deposits(owner_key, self.db_path), db_path=self.db_path)
            sync_maturity_notifications_for_owner(
                owner_key, portfolio_info["maturity_alerts"], db_path=self.db_path, user=updated_user
            )
            items, pg_meta = list_user_notifications_paginated(owner_key, page=1, page_size=8, db_path=self.db_path)
            self._send_json(
                200,
                {"user": updated_user, "notifications": items, "pagination": pg_meta},
                sid,
                is_new,
            )
            return

        if path == "/api/notifications/test":
            owner_key, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user:
                self._send_json(401, {"error": "Sign in to send a test Email / WhatsApp / SMS alert."}, sid, is_new)
                return
            targets = expand_delivery_targets(
                current_user.get("notify_channel", "IN_APP"),
                current_user.get("email", ""),
                current_user.get("phone", ""),
            )
            if not targets:
                self._send_json(
                    422,
                    {"error": "Add an Email or WhatsApp/SMS number and choose an active channel first."},
                    sid,
                    is_new,
                )
                return
            sent = send_test_notification_for_user(current_user, db_path=self.db_path)
            items, pg_meta = list_user_notifications_paginated(owner_key, page=1, page_size=8, db_path=self.db_path)
            self._send_json(
                201,
                {"sent": sent, "notifications": items, "pagination": pg_meta},
                sid,
                is_new,
            )
            return

        if path == "/api/auth/logout":
            clear_pending_identity(sid, db_path=self.db_path)
            new_guest_sid = detach_user_from_session(sid, db_path=self.db_path)
            _LOG.info("User signed out", extra={"event": "auth.logout", "status": 200})
            self._send_json(
                200,
                {"logged_out": True, "csrf_token": generate_csrf_token(new_guest_sid)},
                new_guest_sid,
                True,
            )
            return

        if path == "/api/account/delete":
            _, current_user = resolve_owner_key(sid, self.db_path)
            actor = current_user
            if not actor:
                actor, _promoted = get_pending_identity(sid, self.db_path)
            if not actor:
                self._send_json(401, {"error": "Sign in to delete your account."}, sid, is_new)
                return
            user_row = get_user_by_username(actor["username"], db_path=self.db_path)
            if user_row and user_row["password_hash"] == "!":
                # Google account: no password exists, so the owner confirms by typing their account email
                typed = str(data.get("confirm_email", "")).strip().lower()
                confirmed = bool(typed) and typed == str(actor.get("email", "")).strip().lower()
                fail_msg = "Type your account email address exactly to confirm."
            else:
                pw = data.get("password", "")
                stored_hash = user_row["password_hash"] if user_row else DUMMY_PBKDF2_HASH
                confirmed = isinstance(pw, str) and bool(pw) and verify_password(pw, stored_hash)
                fail_msg = "Current password verification failed."
            if not confirmed:
                _LOG.warning("Account self-deletion failed confirmation", extra={"event": "account.delete_failed", "status": 401})
                self._send_json(401, {"error": fail_msg}, sid, is_new)
                return
            if actor["role"] == "SUPERADMIN" and count_superadmins(self.db_path) <= 1:
                self._send_json(
                    422,
                    {"error": "Cannot delete the sole SUPERADMIN account while active; promote another SuperAdmin first."},
                    sid,
                    is_new,
                )
                return
            new_guest_sid = detach_user_from_session(sid, db_path=self.db_path)
            admin_delete_user(int(actor["id"]), db_path=self.db_path)
            _LOG.info(
                "Account erased by owner role=%s",
                actor["role"],
                extra={"event": "account.self_delete", "status": 200},
            )
            self._send_json(
                200,
                {"deleted": True, "csrf_token": generate_csrf_token(new_guest_sid)},
                new_guest_sid,
                True,
            )
            return

        if path == "/api/portfolio":
            try:
                clean = validate_deposit_payload(data)
            except ValidationError as exc:
                self._send_json(422, {"error": exc.message, "field_errors": exc.field_errors}, sid, is_new)
                return
            owner_key, _ = resolve_owner_key(sid, self.db_path)
            bank_map = get_bank_name_map(self.db_path)
            dep_id = add_user_deposit(owner_key, bank_map[clean["bank_id"]], clean, db_path=self.db_path)
            enriched = enrich_portfolio(list_user_deposits(owner_key, self.db_path), db_path=self.db_path)
            dispatched = sync_maturity_notifications_for_owner(owner_key, enriched["maturity_alerts"], db_path=self.db_path)
            self._send_json(201, {"deposit_id": dep_id, "portfolio": enriched, "dispatched_notifications": dispatched}, sid, is_new)
            return

        if path == "/api/portfolio/sample":
            owner_key, _ = resolve_owner_key(sid, self.db_path)
            bank_map = get_bank_name_map(self.db_path)
            today = date.today()
            samples = [
                {
                    "holder_name": "Self",
                    "holder_is_senior": False,
                    "bank_id": "sbi",
                    "deposit_type": "FD",
                    "principal_or_monthly_inr": 300_000.0,
                    "interest_rate_pct": 6.50,
                    "start_date": (today - timedelta(days=361)).isoformat(),
                    "maturity_date": (today + timedelta(days=4)).isoformat(),
                    "auto_renew": True,
                    "notes": "Sample 4-day urgent maturity FD",
                },
                {
                    "holder_name": "Self",
                    "holder_is_senior": False,
                    "bank_id": "hdfc",
                    "deposit_type": "RD",
                    "principal_or_monthly_inr": 10_000.0,
                    "interest_rate_pct": 6.75,
                    "start_date": (today - timedelta(days=343)).isoformat(),
                    "maturity_date": (today + timedelta(days=22)).isoformat(),
                    "auto_renew": False,
                    "notes": "Sample 1-month advance notice RD",
                },
                {
                    "holder_name": "Parent",
                    "holder_is_senior": True,
                    "bank_id": "bob",
                    "deposit_type": "FD",
                    "principal_or_monthly_inr": 450_000.0,
                    "interest_rate_pct": 7.65,
                    "start_date": (today - timedelta(days=120)).isoformat(),
                    "maturity_date": (today + timedelta(days=420)).isoformat(),
                    "auto_renew": False,
                    "notes": "Senior citizen DICGC-safe FD",
                },
            ]
            add_user_deposits_bulk(
                owner_key,
                [(bank_map[item["bank_id"]], item) for item in samples],
                db_path=self.db_path,
            )
            enriched = enrich_portfolio(list_user_deposits(owner_key, self.db_path), db_path=self.db_path)
            dispatched = sync_maturity_notifications_for_owner(owner_key, enriched["maturity_alerts"], db_path=self.db_path)
            self._send_json(201, {"portfolio": enriched, "dispatched_notifications": dispatched}, sid, is_new)
            return

        if path == "/api/portfolio/delete":
            try:
                dep_id = int(data.get("deposit_id", 0))
            except (TypeError, ValueError):
                dep_id = 0
            if dep_id <= 0:
                self._send_json(422, {"error": "Valid deposit_id required."}, sid, is_new)
                return
            owner_key, _ = resolve_owner_key(sid, self.db_path)
            deleted = delete_user_deposit(owner_key, dep_id, db_path=self.db_path)
            if not deleted:
                self._send_json(404, {"error": "Deposit not found."}, sid, is_new)
                return
            enriched = enrich_portfolio(list_user_deposits(owner_key, self.db_path), db_path=self.db_path)
            self._send_json(200, {"portfolio": enriched}, sid, is_new)
            return

        if path == "/api/equity/upload":
            filename = sanitize_text(data.get("filename", "holdings.csv"), max_len=120)
            content = data.get("content_b64")
            is_b64 = True
            if not isinstance(content, str) or not content.strip():
                content = data.get("csv_text", "")
                is_b64 = False
            if not isinstance(content, str) or not content.strip():
                self._send_json(422, {"error": "Provide an .xlsx or .csv holdings spreadsheet.", "field_errors": {"file": "Empty upload."}}, sid, is_new)
                return
            try:
                parsed_holdings = parse_holdings_file(filename, content, is_base64=is_b64)
            except ValidationError as exc:
                self._send_json(422, {"error": exc.message, "field_errors": exc.field_errors}, sid, is_new)
                return
            owner_key, _ = resolve_owner_key(sid, self.db_path)
            replace_equity_holdings_bulk(owner_key, parsed_holdings, db_path=self.db_path)
            goal = sanitize_text(data.get("goal", ""), max_len=240)
            try:
                slab = float(data.get("tax_slab_pct", 20.0))
            except (TypeError, ValueError):
                slab = 20.0
            deposits = list_user_deposits(owner_key, self.db_path)
            saved_rows = list_equity_holdings(owner_key, self.db_path)
            analysis = analyze_equity_wealth_bridge(saved_rows, deposits, tax_slab_pct=slab, goal_prompt=goal)
            _LOG.info("Equity holdings uploaded count=%d", len(saved_rows), extra={"event": "equity.upload", "status": 201})
            self._send_json(201, {"count": len(saved_rows), "analysis": analysis}, sid, is_new)
            return

        if path == "/api/equity/sample":
            owner_key, _ = resolve_owner_key(sid, self.db_path)
            replace_equity_holdings_bulk(owner_key, list(SAMPLE_EQUITY_HOLDINGS), db_path=self.db_path)
            deposits = list_user_deposits(owner_key, self.db_path)
            saved_rows = list_equity_holdings(owner_key, self.db_path)
            analysis = analyze_equity_wealth_bridge(saved_rows, deposits, tax_slab_pct=20.0)
            self._send_json(201, {"count": len(saved_rows), "analysis": analysis}, sid, is_new)
            return

        if path == "/api/equity/clear":
            owner_key, _ = resolve_owner_key(sid, self.db_path)
            cleared = clear_equity_holdings(owner_key, db_path=self.db_path)
            deposits = list_user_deposits(owner_key, self.db_path)
            analysis = analyze_equity_wealth_bridge([], deposits, tax_slab_pct=20.0)
            self._send_json(200, {"cleared": cleared, "analysis": analysis}, sid, is_new)
            return

        if path == "/api/copilot/ask":
            prompt = str(data.get("prompt", ""))
            try:
                slab = float(data.get("tax_slab_pct", 20.0))
            except (TypeError, ValueError):
                slab = 20.0
            requested_search = bool(data.get("include_live_search", False))
            byok_key = str(data.get("byok_gemini_key", "") or "").strip()
            owner_key, current_user = resolve_owner_key(sid, self.db_path)
            is_super = bool(current_user and has_permission(current_user.get("role"), "copilot.server_key"))
            if byok_key:
                if not current_user:
                    self._send_json(401, {"error": "Sign in required to use your own Gemini API key (BYOK)."}, sid, is_new)
                    return
                if not re.fullmatch(r"AIza[0-9A-Za-z_-]{20,80}", byok_key):
                    self._send_json(422, {"error": "Invalid Gemini API key format."}, sid, is_new)
                    return
            include_search = requested_search and (is_super or bool(byok_key))
            try:
                res = run_vaultstep_copilot(
                    prompt=prompt,
                    owner_key=owner_key,
                    db_path=self.db_path,
                    tax_slab_pct=slab,
                    include_live_search=include_search,
                    api_key_override=byok_key,
                )
            except ValidationError as exc:
                self._send_json(422, {"error": exc.message, "field_errors": exc.field_errors}, sid, is_new)
                return
            if requested_search and not include_search:
                res["live_search_restricted"] = True
            self._send_json(200, {"copilot": res}, sid, is_new)
            return

        if path == "/api/admin/rates/update":
            if not self._check_admin_rate_limit(sid):
                return
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user or not has_permission(current_user["role"], "rates.publish"):
                self._send_json(403, {"error": "Admin role required to publish official rate updates."}, sid, is_new)
                return
            bank_id = sanitize_text(data.get("bank_id", ""), max_len=30).lower()
            try:
                delta_bps = int(data.get("delta_bps", 0))
            except (TypeError, ValueError):
                delta_bps = 0
            if delta_bps < -200 or delta_bps > 200 or delta_bps == 0:
                self._send_json(422, {"error": "delta_bps must be non-zero between -200 and +200."}, sid, is_new)
                return
            try:
                result = simulate_rate_change(bank_id, delta_bps, db_path=self.db_path)
            except ValueError as exc:
                self._send_json(404, {"error": str(exc)}, sid, is_new)
                return
            triggered_items = result.pop("triggered_alerts", [])
            dispatch_triggered_rate_alerts(triggered_items, db_path=self.db_path)
            _LOG.info(
                "Admin published rate update bank=%s delta_bps=%d actor_role=%s",
                bank_id,
                delta_bps,
                current_user["role"],
                extra={"event": "admin.rate_update", "status": 200},
            )
            record_admin_audit(current_user, "rates.publish", bank_id, f"{delta_bps:+d} bps", db_path=self.db_path)
            self._send_json(200, {"published": result, "updated_by": current_user["username"]}, sid, is_new)
            return

        if path == "/api/admin/users/role":
            if not self._check_admin_rate_limit(sid):
                return
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user or not has_permission(current_user["role"], "users.change_role"):
                self._send_json(403, {"error": "Only a SuperAdmin can change roles."}, sid, is_new)
                return
            try:
                target_uid = int(data.get("user_id", 0))
            except (TypeError, ValueError):
                target_uid = 0
            new_role = sanitize_text(data.get("role", ""), max_len=20).upper()
            if target_uid <= 0 or new_role not in VALID_ROLES:
                self._send_json(422, {"error": "Provide a valid user_id and role."}, sid, is_new)
                return
            target_user = get_user_by_id(target_uid, db_path=self.db_path)
            if not target_user:
                self._send_json(404, {"error": "User not found."}, sid, is_new)
                return
            if target_uid == int(current_user["id"]):
                self._send_json(422, {"error": "You cannot change your own role."}, sid, is_new)
                return
            if (target_user["role"] == "SUPERADMIN" or new_role == "SUPERADMIN") and current_user["role"] != "SUPERADMIN":
                self._send_json(403, {"error": "Only a SUPERADMIN can assign or modify a SUPERADMIN role."}, sid, is_new)
                return
            admin_update_user_role(target_uid, new_role, db_path=self.db_path)
            record_admin_audit(
                current_user, "users.change_role", f"@{target_user['username']}", f"{target_user['role']} -> {new_role}", db_path=self.db_path
            )
            _LOG.info(
                "Admin updated user role target_uid=%d new_role=%s actor_role=%s",
                target_uid,
                new_role,
                current_user["role"],
                extra={"event": "admin.role_update", "status": 200},
            )
            summary = admin_list_users(db_path=self.db_path)
            # admin_invite_code removed from API responses
            self._send_json(200, {"updated": True, "summary": summary}, sid, is_new)
            return

        if path == "/api/admin/users/delete":
            if not self._check_admin_rate_limit(sid):
                return
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user or not has_permission(current_user["role"], "users.delete"):
                _LOG.warning(
                    "Permission denied users.delete signed_in=%s role=%s", bool(current_user),
                    current_user["role"] if current_user else "-", extra={"event": "authz.denied", "status": 403},
                )
                self._send_json(403, {"error": "Admin role required." if current_user else "Your session has ended. Please sign in again."}, sid, is_new)
                return
            try:
                target_uid = int(data.get("user_id", 0))
            except (TypeError, ValueError):
                target_uid = 0
            if target_uid <= 0:
                self._send_json(422, {"error": "Provide a valid user_id."}, sid, is_new)
                return
            if target_uid == int(current_user["id"]):
                self._send_json(422, {"error": "Cannot delete your own active Admin/SuperAdmin account."}, sid, is_new)
                return
            target_user = get_user_by_id(target_uid, db_path=self.db_path)
            if not target_user:
                self._send_json(404, {"error": "User not found."}, sid, is_new)
                return
            if not can_delete_user(current_user["role"], target_user["role"]):
                self._send_json(403, {"error": "Only a SUPERADMIN can delete Admin or SuperAdmin accounts."}, sid, is_new)
                return
            admin_delete_user(target_uid, db_path=self.db_path)
            record_admin_audit(current_user, "users.delete", f"@{target_user['username']}", target_user["role"], db_path=self.db_path)
            _LOG.info(
                "Admin deleted user target_uid=%d actor_role=%s",
                target_uid,
                current_user["role"],
                extra={"event": "admin.delete_user", "status": 200},
            )
            summary = admin_list_users(db_path=self.db_path)
            # admin_invite_code removed from API responses
            self._send_json(200, {"deleted": True, "summary": summary}, sid, is_new)
            return

        if path == "/api/admin/users/purge-dormant":
            if not self._check_admin_rate_limit(sid):
                return
            _, current_user = resolve_owner_key(sid, self.db_path)
            if not current_user or not has_permission(current_user["role"], "guests.purge"):
                self._send_json(403, {"error": "Admin role required."}, sid, is_new)
                return
            purged = admin_purge_dormant(sid, db_path=self.db_path)
            record_admin_audit(current_user, "guests.purge", "guest sessions", f"{purged.get('purged_guest_sessions', 0)} removed", db_path=self.db_path)
            _LOG.info(
                "Admin purged dormant guest sessions count=%d actor_role=%s",
                purged.get("purged_guest_sessions", 0),
                current_user["role"],
                extra={"event": "admin.purge_dormant", "status": 200},
            )
            summary = admin_list_users(db_path=self.db_path)
            # admin_invite_code removed from API responses
            self._send_json(200, {"purged": purged, "summary": summary}, sid, is_new)
            return

        self._send_json(404, {"error": "API endpoint not found."}, sid, is_new)


def create_server(
    host: str = "127.0.0.1",
    port: int = 8080,
    db_path: Path = DB_PATH,
    quiet: bool = False,
) -> ThreadingHTTPServer:
    configure_logging()
    init_db(db_path)
    seed_rates_if_empty(db_path)
    server = ThreadingHTTPServer((host, port), VaultStepHandler)
    server.db_path = db_path  # type: ignore[attr-defined]
    server.rate_limiter = SlidingWindowRateLimiter(max_requests=120, window_seconds=60)  # type: ignore[attr-defined]
    server.auth_rate_limiter = SlidingWindowRateLimiter(max_requests=8, window_seconds=60)  # type: ignore[attr-defined]
    server.admin_rate_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)  # type: ignore[attr-defined]
    server.quiet = quiet  # type: ignore[attr-defined]
    return server
