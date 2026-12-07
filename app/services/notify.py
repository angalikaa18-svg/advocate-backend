import json
import logging
import smtplib
import time
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import decrypt_secret
from app.models import Connection, NotificationLog

logger = logging.getLogger("lexmarx.notify")


def _smtp_config(db: Session) -> tuple[Connection | None, dict[str, str]]:
    conn = db.scalar(select(Connection).where(Connection.name == "Email notifications"))
    if not conn or conn.status != "Connected":
        return conn, {}
    raw = decrypt_secret(conn.config_encrypted)
    if not raw:
        return conn, {}
    try:
        data = json.loads(raw)
        return conn, {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return conn, {}


def send_email(db: Session, to_email: str, subject: str, body: str) -> bool:
    conn, cfg = _smtp_config(db)
    if not conn or conn.status != "Connected" or not cfg.get("host"):
        msg = "SMTP connection is not Connected; email not sent."
        logger.warning("%s (to=%s, subject=%s)", msg, to_email, subject)
        db.add(NotificationLog(channel="email", recipient=to_email, subject=subject, status="skipped", error=msg))
        db.commit()
        return False

    host = cfg.get("host", "").strip()
    port = int(cfg.get("port", "587") or 587)
    use_tls = cfg.get("useTls", "true").lower() != "false"
    username = cfg.get("username", "").strip()
    password = cfg.get("password", "")
    from_email = cfg.get("fromEmail", "").strip() or username or "noreply@lexandmarx.in"

    email_msg = EmailMessage()
    email_msg["From"] = from_email
    email_msg["To"] = to_email
    email_msg["Subject"] = subject
    email_msg.set_content(body)

    last_err = ""
    for attempt in range(3):
        try:
            if port == 465:
                with smtplib.SMTP_SSL(host, port, timeout=10) as server:
                    if username and password:
                        server.login(username, password)
                    server.send_message(email_msg)
            else:
                with smtplib.SMTP(host, port, timeout=10) as server:
                    server.ehlo()
                    if use_tls:
                        server.starttls()
                        server.ehlo()
                    if username and password:
                        server.login(username, password)
                    server.send_message(email_msg)
            db.add(NotificationLog(channel="email", recipient=to_email, subject=subject, status="sent", error=""))
            db.commit()
            return True
        except Exception as exc:
            last_err = str(exc)
            if attempt < 2:
                time.sleep(0.5 * (2 ** attempt))

    logger.error("Failed to send email to %s after 3 attempts: %s", to_email, last_err)
    db.add(NotificationLog(channel="email", recipient=to_email, subject=subject, status="failed", error=last_err))
    db.commit()
    return False


def send_whatsapp_template(db: Session, to_phone: str, template_name: str, body_params: list[str]) -> bool:
    from app.connectors.base import ConnectorError
    from app.connectors.whatsapp import WhatsAppConnector

    conn = db.scalar(select(Connection).where(Connection.name == "WhatsApp reminders"))
    if not conn or conn.status != "Connected":
        msg = "WhatsApp reminders is not Connected; message not sent."
        db.add(NotificationLog(channel="whatsapp", recipient=to_phone, subject=template_name, status="skipped", error=msg))
        db.commit()
        return False
    raw = decrypt_secret(conn.config_encrypted)
    cfg = json.loads(raw) if raw else {}
    try:
        WhatsAppConnector(cfg.get("phoneNumberId", ""), cfg.get("accessToken", "")).send_template(to_phone, template_name, body_params)
        db.add(NotificationLog(channel="whatsapp", recipient=to_phone, subject=template_name, status="sent", error=""))
        db.commit()
        return True
    except ConnectorError as exc:
        db.add(NotificationLog(channel="whatsapp", recipient=to_phone, subject=template_name, status="failed", error=str(exc)))
        db.commit()
        return False


def send_sms(db: Session, to_phone: str, message: str) -> bool:
    from app.connectors.base import ConnectorError
    from app.connectors.sms import SMSConnector

    conn = db.scalar(select(Connection).where(Connection.name == "SMS alerts"))
    if not conn or conn.status != "Connected":
        msg = "SMS alerts is not Connected; message not sent."
        db.add(NotificationLog(channel="sms", recipient=to_phone, subject="SMS", status="skipped", error=msg))
        db.commit()
        return False
    raw = decrypt_secret(conn.config_encrypted)
    cfg = json.loads(raw) if raw else {}
    try:
        SMSConnector(cfg.get("provider", "twilio"), cfg.get("accountSid", ""), cfg.get("authToken", ""), cfg.get("fromNumber", "")).send(to_phone, message)
        db.add(NotificationLog(channel="sms", recipient=to_phone, subject="SMS", status="sent", error=""))
        db.commit()
        return True
    except ConnectorError as exc:
        db.add(NotificationLog(channel="sms", recipient=to_phone, subject="SMS", status="failed", error=str(exc)))
        db.commit()
        return False
