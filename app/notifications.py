"""Multi-channel notification dispatcher (Email SMTP, WhatsApp webhook, SMS webhook, and POC outbox)."""

from __future__ import annotations

import json
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from app.config import (
    APP_NAME,
    DB_PATH,
    SMS_TOKEN,
    SMS_WEBHOOK_URL,
    SMTP_FROM,
    SMTP_HOST,
    SMTP_PASS,
    SMTP_PORT,
    SMTP_USER,
    WHATSAPP_TOKEN,
    WHATSAPP_WEBHOOK_URL,
)
from app.db import (
    filter_existing_notification_dedupes,
    get_user_by_id,
    has_notification_dedupe,
    list_user_notifications,
    log_notification_outbox,
)
from app.telemetry import get_logger

_LOG = get_logger("notifications")


def expand_delivery_targets(notify_channel: str, email: str, phone: str) -> list[tuple[str, str]]:
    """Expand a user's channel preference into concrete (channel, recipient) pairs."""
    pref = str(notify_channel or "IN_APP").upper()
    targets: list[tuple[str, str]] = []
    if pref == "EMAIL" and email:
        targets.append(("EMAIL", email))
    elif pref == "WHATSAPP" and phone:
        targets.append(("WHATSAPP", phone))
    elif pref == "SMS" and phone:
        targets.append(("SMS", phone))
    elif pref == "ALL":
        if email:
            targets.append(("EMAIL", email))
        if phone:
            targets.append(("WHATSAPP", phone))
            targets.append(("SMS", phone))
    return targets


def _send_email_smtp(recipient: str, subject: str, body: str) -> tuple[str, str]:
    if not SMTP_HOST:
        return "LOGGED_POC", "POC Outbox ready — set VAULTSTEP_SMTP_HOST to dispatch live SMTP emails."
    msg = EmailMessage()
    msg["From"] = SMTP_FROM
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=8) as server:
            server.ehlo()
            if SMTP_PORT in (587, 2525):
                server.starttls()
                server.ehlo()
            if SMTP_USER and SMTP_PASS:
                server.login(SMTP_USER, SMTP_PASS)
            server.send_message(msg)
        return "SENT_LIVE", f"Dispatched via SMTP ({SMTP_HOST})."
    except Exception as exc:
        _LOG.warning("SMTP dispatch failed (%s): %s", SMTP_HOST, str(exc)[:160], extra={"event": "notify.smtp_failed"})
        return "FAILED", f"SMTP error: {str(exc)[:160]}"


def _post_webhook(url: str, token: str, payload: dict[str, Any], label: str, env_hint: str) -> tuple[str, str]:
    if not url:
        return "LOGGED_POC", f"POC Outbox ready — set {env_hint} for live {label} delivery."
    body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return "SENT_LIVE", f"Delivered via {label} webhook (HTTP {resp.status})."
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        _LOG.warning("%s webhook dispatch failed: %s", label, str(exc)[:160], extra={"event": "notify.webhook_failed"})
        return "FAILED", f"{label} webhook error: {str(exc)[:160]}"


def dispatch_via_channel(channel: str, recipient: str, subject: str, body: str) -> tuple[str, str]:
    """Dispatch single message via EMAIL SMTP or WHATSAPP/SMS gateway, or record POC outbox entry."""
    if channel == "EMAIL":
        return _send_email_smtp(recipient, subject, body)
    if channel == "WHATSAPP":
        return _post_webhook(
            WHATSAPP_WEBHOOK_URL,
            WHATSAPP_TOKEN,
            {"channel": "whatsapp", "to": recipient, "subject": subject, "message": body},
            "WhatsApp",
            "VAULTSTEP_WHATSAPP_WEBHOOK_URL",
        )
    if channel == "SMS":
        return _post_webhook(
            SMS_WEBHOOK_URL,
            SMS_TOKEN,
            {"channel": "sms", "to": recipient, "message": f"{subject}: {body}"[:320]},
            "SMS",
            "VAULTSTEP_SMS_WEBHOOK_URL",
        )
    return "FAILED", f"Unsupported channel: {channel}"


def dispatch_user_notification(
    user: dict[str, Any],
    event_type: str,
    subject: str,
    message_body: str,
    dedupe_prefix: str = "",
    db_path: Path = DB_PATH,
) -> list[dict[str, Any]]:
    """Send/log notifications to all configured channels for a registered user."""
    uid = int(user["id"])
    owner_key = f"user:{uid}"
    targets = expand_delivery_targets(
        user.get("notify_channel", "IN_APP"),
        user.get("email", ""),
        user.get("phone", ""),
    )
    dispatched: list[dict[str, Any]] = []
    for channel, recipient in targets:
        dedupe_key = f"{dedupe_prefix}:{channel}" if dedupe_prefix else ""
        if dedupe_key and has_notification_dedupe(owner_key, dedupe_key, db_path=db_path):
            continue
        status, note = dispatch_via_channel(channel, recipient, subject, message_body)
        nid = log_notification_outbox(
            owner_key=owner_key,
            user_id=uid,
            channel=channel,
            recipient=recipient,
            event_type=event_type,
            subject=subject,
            message_body=message_body,
            delivery_status=status,
            provider_note=note,
            dedupe_key=dedupe_key,
            db_path=db_path,
        )
        if nid:
            dispatched.append(
                {
                    "id": nid,
                    "channel": channel,
                    "recipient": recipient,
                    "event_type": event_type,
                    "delivery_status": status,
                }
            )
    return dispatched


def sync_maturity_notifications_for_owner(
    owner_key: str,
    maturity_alerts: list[dict[str, Any]],
    db_path: Path = DB_PATH,
    user: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Idempotently dispatch 5-day and 1-month maturity reminders for registered users."""
    if not owner_key.startswith("user:") or not maturity_alerts:
        return []
    uid = int(owner_key.split(":", 1)[1])
    resolved_user = user or get_user_by_id(uid, db_path=db_path)
    if not resolved_user:
        return []

    targets = expand_delivery_targets(
        resolved_user.get("notify_channel", "IN_APP"),
        resolved_user.get("email", ""),
        resolved_user.get("phone", ""),
    )
    if not targets:
        return []

    candidate_keys = [
        f"maturity:{int(alert['deposit_id'])}:{alert['stage']}:{channel}"
        for alert in maturity_alerts
        if str(alert.get("stage")) in ("URGENT_5_DAY", "NOTICE_1_MONTH")
        for channel, _ in targets
    ]
    if not candidate_keys:
        return []
    existing_keys = filter_existing_notification_dedupes(owner_key, candidate_keys, db_path=db_path)

    sent: list[dict[str, Any]] = []
    for alert in maturity_alerts:
        dep_id = int(alert["deposit_id"])
        stage = str(alert["stage"])
        if stage not in ("URGENT_5_DAY", "NOTICE_1_MONTH"):
            continue
        window = "5-Day Urgent Maturity Alert" if stage == "URGENT_5_DAY" else "1-Month Advance Maturity Alert"
        subject = f"[{APP_NAME}] {window}: {alert['bank_name']} {alert['deposit_type']}"
        body = (
            f"Hi {resolved_user['display_name']}, {alert['message']} "
            f"(Maturity Date: {alert['maturity_date']}, {alert['days_to_maturity']} day(s) left). "
            "Open VaultStep /portfolio to review your AI reinvestment suggestion."
        )
        event_type = f"MATURITY_{'5_DAY' if stage == 'URGENT_5_DAY' else '1_MONTH'}"
        for channel, recipient in targets:
            dedupe_key = f"maturity:{dep_id}:{stage}:{channel}"
            if dedupe_key in existing_keys:
                continue
            status, note = dispatch_via_channel(channel, recipient, subject, body)
            nid = log_notification_outbox(
                owner_key=owner_key,
                user_id=uid,
                channel=channel,
                recipient=recipient,
                event_type=event_type,
                subject=subject,
                message_body=body,
                delivery_status=status,
                provider_note=note,
                dedupe_key=dedupe_key,
                db_path=db_path,
            )
            if nid:
                existing_keys.add(dedupe_key)
                sent.append(
                    {
                        "id": nid,
                        "channel": channel,
                        "recipient": recipient,
                        "event_type": event_type,
                        "delivery_status": status,
                    }
                )
    return sent


def dispatch_triggered_rate_alerts(
    triggered_alerts: list[dict[str, Any]],
    db_path: Path = DB_PATH,
) -> list[dict[str, Any]]:
    """Dispatch Email/WhatsApp/SMS alerts for newly triggered rate-watch entries."""
    sent: list[dict[str, Any]] = []
    for item in triggered_alerts:
        owner_key = str(item.get("owner_key", ""))
        if not owner_key.startswith("user:"):
            continue
        uid = int(owner_key.split(":", 1)[1])
        user = get_user_by_id(uid, db_path=db_path)
        if not user:
            continue
        alert_id = int(item["alert_id"])
        subject = f"[{APP_NAME}] Bank Rate Alert Triggered: {item['bank_name']}"
        body = f"Hi {user['display_name']}, {item['message']} Review best slabs at VaultStep /rates."
        sent.extend(
            dispatch_user_notification(
                user=user,
                event_type="RATE_ALERT",
                subject=subject,
                message_body=body,
                dedupe_prefix=f"rate_alert:{alert_id}",
                db_path=db_path,
            )
        )
    return sent


def send_test_notification_for_user(user: dict[str, Any], db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    """Send an immediate test notification across the user's configured Email/WhatsApp/SMS channels."""
    subject = f"[{APP_NAME}] Test Maturity & Rate Alert Confirmation"
    body = (
        f"Hi {user['display_name']}, your {APP_NAME} alert channel ({user.get('notify_channel', 'IN_APP')}) "
        f"is active. You will receive 5-day/1-month FD/RD maturity reminders and bank rate alerts here."
    )
    return dispatch_user_notification(
        user=user,
        event_type="TEST_NOTIFICATION",
        subject=subject,
        message_body=body,
        dedupe_prefix="",
        db_path=db_path,
    )
