import json
import smtplib
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require
from app.core.security import decrypt_secret, encrypt_secret
from app.db.session import get_db
from app.models import Connection, User
from app.schemas.common import CamelModel
from app.schemas.modules import ConnectionIn, ConnectionOut
from app.services.notify import send_email

router = APIRouter(prefix="/connections", tags=["Connections"])

PROVIDER_SCHEMAS = {
    "Email notifications": {
        "provider": "smtp",
        "fields": [
            {"key": "host", "label": "SMTP host", "secret": False, "placeholder": "smtp.example.com"},
            {"key": "port", "label": "SMTP port", "secret": False, "placeholder": "587"},
            {"key": "username", "label": "Username", "secret": False, "placeholder": "alerts@lexandmarx.in"},
            {"key": "password", "label": "Password", "secret": True, "placeholder": "App password"},
            {"key": "fromEmail", "label": "From email", "secret": False, "placeholder": "alerts@lexandmarx.in"},
            {"key": "useTls", "label": "Use TLS (true/false)", "secret": False, "placeholder": "true"},
        ],
    },
    "SMS alerts": {
        "provider": "sms",
        "fields": [
            {"key": "provider", "label": "SMS provider", "secret": False, "placeholder": "Twilio / MSG91"},
            {"key": "accountSid", "label": "Account SID", "secret": False, "placeholder": "AC..."},
            {"key": "authToken", "label": "Auth token", "secret": True, "placeholder": "Secret token"},
            {"key": "fromNumber", "label": "Sender ID / Number", "secret": False, "placeholder": "+91..."},
        ],
    },
    "WhatsApp reminders": {
        "provider": "whatsapp",
        "fields": [
            {"key": "phoneNumberId", "label": "Phone number ID", "secret": False, "placeholder": "123456789"},
            {"key": "businessAccountId", "label": "Business account ID", "secret": False, "placeholder": "987654321"},
            {"key": "accessToken", "label": "Access token", "secret": True, "placeholder": "Permanent token"},
        ],
    },
    "Google Calendar": {
        "provider": "google_calendar",
        "fields": [
            {"key": "clientId", "label": "OAuth Client ID", "secret": False, "placeholder": "...apps.googleusercontent.com"},
            {"key": "clientSecret", "label": "OAuth Client Secret", "secret": True, "placeholder": "Client secret"},
            {"key": "calendarId", "label": "Calendar ID", "secret": False, "placeholder": "primary"},
        ],
    },
    "Cloud storage": {
        "provider": "cloud_storage",
        "fields": [
            {"key": "provider", "label": "Provider", "secret": False, "placeholder": "S3 / GCS"},
            {"key": "bucket", "label": "Bucket name", "secret": False, "placeholder": "lexmarx-docs"},
            {"key": "accessKeyId", "label": "Access key ID", "secret": False, "placeholder": "AKIA..."},
            {"key": "secretAccessKey", "label": "Secret access key", "secret": True, "placeholder": "Secret key"},
        ],
    },
    "eCourts services": {
        "provider": "ecourts",
        "fields": [
            {"key": "apiUrl", "label": "API endpoint", "secret": False, "placeholder": "https://api.ecourts.gov.in/..."},
            {"key": "apiKey", "label": "API key", "secret": True, "placeholder": "eCourts API key"},
        ],
    },
    "Madras High Court website": {
        "provider": "high_court",
        "fields": [
            {"key": "apiUrl", "label": "API endpoint", "secret": False, "placeholder": "https://hcmadras.tn.gov.in/..."},
            {"key": "apiKey", "label": "API key", "secret": True, "placeholder": "High Court API key"},
        ],
    },
}
DEFAULT_SCHEMA = {
    "provider": "custom",
    "fields": [
        {"key": "apiUrl", "label": "API endpoint", "secret": False, "placeholder": "https://..."},
        {"key": "apiKey", "label": "API key", "secret": True, "placeholder": "API key"},
    ],
}


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "Admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access required")
    return user


def get_or_404(db: Session, conn_id: int) -> Connection:
    c = db.get(Connection, conn_id)
    if not c:
        raise HTTPException(404, "Connection not found")
    return c


def _schema_for(name: str) -> dict:
    return PROVIDER_SCHEMAS.get(name, DEFAULT_SCHEMA)


def _load_config(c: Connection) -> dict[str, str]:
    raw = decrypt_secret(c.config_encrypted)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def _mask_value(val: str) -> str:
    if not val:
        return ""
    if len(val) <= 4:
        return "••••"
    return "••••" + val[-4:]


def _masked_response(c: Connection) -> dict:
    schema = _schema_for(c.name)
    cfg = _load_config(c)
    masked = {}
    for f in schema["fields"]:
        k = f["key"]
        v = cfg.get(k, "")
        masked[k] = _mask_value(v) if f["secret"] else v
    return {"id": c.id, "name": c.name, "provider": schema["provider"], "fields": schema["fields"], "values": masked}


class ConnectionSettingsIn(CamelModel):
    values: dict[str, str]


@router.get("", response_model=list[ConnectionOut])
def list_connections(db: Session = Depends(get_db), _=Depends(require("connections.read"))):
    return db.scalars(select(Connection).order_by(Connection.id)).all()


@router.post("", response_model=ConnectionOut, status_code=201)
def create_connection(data: ConnectionIn, db: Session = Depends(get_db), _=Depends(require("connections.write"))):
    if db.scalar(select(Connection.id).where(Connection.name == data.name)):
        raise HTTPException(409, "A connection with this name already exists")
    c = Connection(name=data.name, description=data.description, status="Not connected", last_error="")
    db.add(c); db.commit(); db.refresh(c)
    return c


@router.post("/{conn_id}/disconnect", response_model=ConnectionOut)
def disconnect(conn_id: int, db: Session = Depends(get_db), _=Depends(require("connections.write"))):
    c = get_or_404(db, conn_id)
    c.status, c.last_sync, c.last_error = "Not connected", None, ""
    db.commit(); db.refresh(c)
    return c


@router.get("/{conn_id}/settings")
def get_connection_settings(conn_id: int, db: Session = Depends(get_db), _=Depends(require_admin)):
    return _masked_response(get_or_404(db, conn_id))


@router.put("/{conn_id}/settings")
def save_connection_settings(conn_id: int, data: ConnectionSettingsIn, db: Session = Depends(get_db), _=Depends(require_admin)):
    c = get_or_404(db, conn_id)
    schema = _schema_for(c.name)
    existing = _load_config(c)
    updated: dict[str, str] = {}
    for f in schema["fields"]:
        k = f["key"]
        incoming = str(data.values.get(k, "")).strip()
        if f["secret"]:
            if incoming.startswith("••••"):
                updated[k] = existing.get(k, "")
            else:
                updated[k] = incoming
        else:
            updated[k] = incoming
    c.config_encrypted = encrypt_secret(json.dumps(updated))
    c.status = "Saved (not verified)"
    c.last_error = ""
    db.commit(); db.refresh(c)
    return _masked_response(c)


@router.post("/{conn_id}/test-and-enable")
def test_and_enable(conn_id: int, db: Session = Depends(get_db), _=Depends(require_admin)):
    c = get_or_404(db, conn_id)
    schema = _schema_for(c.name)
    if schema["provider"] in ("ecourts", "high_court"):
        from app.connectors.base import ConnectorError
        from app.connectors.ecourts_vendor import ECourtsVendorConnector

        cfg = _load_config(c)
        if schema["provider"] == "high_court" and (not cfg.get("apiUrl") or not cfg.get("apiKey")):
            ec = db.scalar(select(Connection).where(Connection.name == "eCourts services"))
            if ec:
                cfg = _load_config(ec)
        try:
            res = ECourtsVendorConnector(cfg.get("apiUrl", ""), cfg.get("apiKey", "")).test()
            now = datetime.now(timezone.utc)
            c.status = "Connected"
            c.last_sync = now
            c.last_success_at = now
            c.last_error = ""
            db.commit()
            return {"ok": True, "status": c.status, "message": res["message"]}
        except ConnectorError as exc:
            c.status = "Error"
            c.last_error = str(exc)
            db.commit()
            return {"ok": False, "status": c.status, "message": c.last_error}

    if schema["provider"] == "whatsapp":
        from app.connectors.base import ConnectorError
        from app.connectors.whatsapp import WhatsAppConnector

        cfg = _load_config(c)
        try:
            res = WhatsAppConnector(cfg.get("phoneNumberId", ""), cfg.get("accessToken", "")).test()
            now = datetime.now(timezone.utc)
            c.status = "Connected"
            c.last_sync = now
            c.last_success_at = now
            c.last_error = ""
            db.commit()
            return {"ok": True, "status": c.status, "message": res["message"]}
        except ConnectorError as exc:
            c.status = "Error"
            c.last_error = str(exc)
            db.commit()
            return {"ok": False, "status": c.status, "message": c.last_error}

    if schema["provider"] == "sms":
        from app.connectors.base import ConnectorError
        from app.connectors.sms import SMSConnector

        cfg = _load_config(c)
        try:
            res = SMSConnector(cfg.get("provider", "twilio"), cfg.get("accountSid", ""), cfg.get("authToken", ""), cfg.get("fromNumber", "")).test()
            now = datetime.now(timezone.utc)
            c.status = "Connected"
            c.last_sync = now
            c.last_success_at = now
            c.last_error = ""
            db.commit()
            return {"ok": True, "status": c.status, "message": res["message"]}
        except ConnectorError as exc:
            c.status = "Error"
            c.last_error = str(exc)
            db.commit()
            return {"ok": False, "status": c.status, "message": c.last_error}

    if schema["provider"] == "google_calendar":
        from app.connectors.base import ConnectorError
        from app.connectors.google_calendar import GoogleCalendarConnector

        cfg = _load_config(c)
        try:
            res = GoogleCalendarConnector(cfg.get("refreshToken", ""), cfg.get("calendarId", "primary")).test()
            now = datetime.now(timezone.utc)
            c.status = "Connected"
            c.last_sync = now
            c.last_success_at = now
            c.last_error = ""
            db.commit()
            return {"ok": True, "status": c.status, "message": res["message"]}
        except ConnectorError as exc:
            c.status = "Error"
            c.last_error = str(exc)
            db.commit()
            return {"ok": False, "status": c.status, "message": c.last_error}

    if schema["provider"] == "cloud_storage":
        from app.connectors.base import ConnectorError
        from app.services.storage import S3Storage

        cfg = _load_config(c)
        try:
            res = S3Storage(cfg.get("bucket", ""), cfg.get("accessKeyId", ""), cfg.get("secretAccessKey", "")).test()
            now = datetime.now(timezone.utc)
            c.status = "Connected"
            c.last_sync = now
            c.last_success_at = now
            c.last_error = ""
            db.commit()
            return {"ok": True, "status": c.status, "message": res["message"]}
        except ConnectorError as exc:
            c.status = "Error"
            c.last_error = str(exc)
            db.commit()
            return {"ok": False, "status": c.status, "message": c.last_error}

    if schema["provider"] != "smtp":
        c.last_error = "Not implemented yet"
        db.commit()
        return {"ok": False, "status": c.status, "message": "Not implemented yet"}

    cfg = _load_config(c)
    host = cfg.get("host", "").strip()
    port_str = cfg.get("port", "587").strip() or "587"
    if not host:
        c.status = "Error"
        c.last_error = "SMTP host is required."
        db.commit()
        return {"ok": False, "status": c.status, "message": c.last_error}
    try:
        port = int(port_str)
    except ValueError:
        c.status = "Error"
        c.last_error = "SMTP port must be a number."
        db.commit()
        return {"ok": False, "status": c.status, "message": c.last_error}

    use_tls = cfg.get("useTls", "true").lower() != "false"
    username = cfg.get("username", "").strip()
    password = cfg.get("password", "")
    try:
        if port == 465:
            server = smtplib.SMTP_SSL(host, port, timeout=5)
        else:
            server = smtplib.SMTP(host, port, timeout=5)
            server.ehlo()
            if use_tls:
                server.starttls()
                server.ehlo()
        if username and password:
            server.login(username, password)
        server.quit()
        now = datetime.now(timezone.utc)
        c.status = "Connected"
        c.last_sync = now
        c.last_success_at = now
        c.last_error = ""
        db.commit()
        return {"ok": True, "status": c.status, "message": "SMTP connection succeeded."}
    except Exception as exc:
        c.status = "Error"
        c.last_error = f"SMTP test failed: {exc}"
        db.commit()
        return {"ok": False, "status": c.status, "message": c.last_error}


@router.post("/{conn_id}/send-test-email")
def send_test_email(conn_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    c = get_or_404(db, conn_id)
    if _schema_for(c.name)["provider"] != "smtp":
        return {"ok": False, "message": "Not implemented yet"}
    ok = send_email(db, admin.email, "Lex & Marx SMTP test", "This is a test email from Lex & Marx Case Desk.")
    return {"ok": ok, "message": f"Test email sent to {admin.email}." if ok else "SMTP is not connected or sending failed."}


@router.get("/google/auth-url")
def google_auth_url(_=Depends(require_admin)):
    from urllib.parse import urlencode
    from app.core.config import settings

    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(422, "GOOGLE_CLIENT_ID is not configured")
    params = urlencode({
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "https://www.googleapis.com/auth/calendar.events",
        "access_type": "offline",
        "prompt": "consent",
    })
    return {"url": f"https://accounts.google.com/o/oauth2/v2/auth?{params}"}


class GoogleCallbackIn(CamelModel):
    code: str


@router.post("/google/callback")
def google_callback(data: GoogleCallbackIn, db: Session = Depends(get_db), _=Depends(require_admin)):
    import httpx
    from app.core.config import settings

    resp = httpx.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": data.code,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": settings.GOOGLE_REDIRECT_URI,
            "grant_type": "authorization_code",
        },
        timeout=10.0,
    )
    if resp.status_code >= 400:
        raise HTTPException(400, "Failed to exchange Google authorization code")
    refresh_token = resp.json().get("refresh_token", "")
    if not refresh_token:
        raise HTTPException(400, "No refresh_token returned by Google")
    c = db.scalar(select(Connection).where(Connection.name == "Google Calendar"))
    if not c:
        raise HTTPException(404, "Google Calendar connection not found")
    cfg = _load_config(c)
    cfg["refreshToken"] = refresh_token
    cfg.setdefault("calendarId", "primary")
    now = datetime.now(timezone.utc)
    c.config_encrypted = encrypt_secret(json.dumps(cfg))
    c.status = "Connected"
    c.last_sync = now
    c.last_success_at = now
    c.last_error = ""
    db.commit()
    return {"ok": True, "status": c.status}


@router.delete("/{conn_id}", status_code=204)
def delete_connection(conn_id: int, db: Session = Depends(get_db), _=Depends(require("connections.delete"))):
    db.delete(get_or_404(db, conn_id)); db.commit()
