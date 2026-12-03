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
    c = Connection(**data.model_dump()); db.add(c); db.commit(); db.refresh(c)
    return c


@router.post("/{conn_id}/connect", response_model=ConnectionOut)
def connect(conn_id: int, db: Session = Depends(get_db), _=Depends(require("connections.write"))):
    c = get_or_404(db, conn_id)
    c.status, c.last_sync = "Connected", datetime.now(timezone.utc)
    db.commit(); db.refresh(c)
    return c


@router.post("/{conn_id}/disconnect", response_model=ConnectionOut)
def disconnect(conn_id: int, db: Session = Depends(get_db), _=Depends(require("connections.write"))):
    c = get_or_404(db, conn_id)
    c.status, c.last_sync = "Not connected", None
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
    db.commit(); db.refresh(c)
    return _masked_response(c)


@router.post("/{conn_id}/test")
def test_connection(conn_id: int, db: Session = Depends(get_db), _=Depends(require_admin)):
    c = get_or_404(db, conn_id)
    schema = _schema_for(c.name)
    if schema["provider"] != "smtp":
        return {"ok": False, "status": c.status, "message": "Testing is not supported yet for this provider."}

    cfg = _load_config(c)
    host = cfg.get("host", "").strip()
    port_str = cfg.get("port", "587").strip() or "587"
    if not host:
        c.status = "Setup required"
        db.commit()
        return {"ok": False, "status": c.status, "message": "SMTP host is required."}
    try:
        port = int(port_str)
    except ValueError:
        c.status = "Setup required"
        db.commit()
        return {"ok": False, "status": c.status, "message": "SMTP port must be a number."}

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
        c.status = "Connected"
        c.last_sync = datetime.now(timezone.utc)
        db.commit()
        return {"ok": True, "status": c.status, "message": "SMTP connection succeeded."}
    except Exception as exc:
        c.status = "Setup required"
        db.commit()
        return {"ok": False, "status": c.status, "message": f"SMTP test failed: {exc}"}


@router.delete("/{conn_id}", status_code=204)
def delete_connection(conn_id: int, db: Session = Depends(get_db), _=Depends(require("connections.delete"))):
    db.delete(get_or_404(db, conn_id)); db.commit()
