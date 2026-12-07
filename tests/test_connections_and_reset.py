def test_connection_settings_encryption_and_test(client, admin, clerk_headers):
    conns = client.get("/api/connections", headers=admin).json()
    smtp_conn = next(c for c in conns if c["name"] == "Email notifications")
    sms_conn = next(c for c in conns if c["name"] == "SMS alerts")

    # Non-admin cannot access settings or test-and-enable
    assert client.get(f"/api/connections/{smtp_conn['id']}/settings", headers=clerk_headers).status_code == 403
    assert client.put(f"/api/connections/{smtp_conn['id']}/settings", headers=clerk_headers, json={"values": {}}).status_code == 403
    assert client.post(f"/api/connections/{smtp_conn['id']}/test-and-enable", headers=clerk_headers).status_code == 403

    # Admin saves SMTP settings; secret is masked to last 4 chars and status becomes Saved (not verified)
    saved = client.put(
        f"/api/connections/{smtp_conn['id']}/settings",
        headers=admin,
        json={"values": {"host": "127.0.0.1", "port": "59999", "username": "u", "password": "my-super-secret-9876", "fromEmail": "a@b.com", "useTls": "false"}},
    )
    assert saved.status_code == 200
    assert saved.json()["values"]["password"] == "••••9876"
    assert "my-super-secret-9876" not in saved.text
    conns = client.get("/api/connections", headers=admin).json()
    assert next(c for c in conns if c["id"] == smtp_conn["id"])["status"] == "Saved (not verified)"

    # Real SMTP test fails on closed port and sets status to Error
    tested = client.post(f"/api/connections/{smtp_conn['id']}/test-and-enable", headers=admin)
    assert tested.status_code == 200
    assert tested.json()["ok"] is False
    assert tested.json()["status"] == "Error"

    # Missing SMS credentials sets Error and never becomes Connected
    sms_test = client.post(f"/api/connections/{sms_conn['id']}/test-and-enable", headers=admin)
    assert sms_test.status_code == 200
    assert sms_test.json()["ok"] is False
    assert sms_test.json()["status"] == "Error"


def test_forgot_and_reset_password(client, monkeypatch):
    import hashlib
    from app.db.session import SessionLocal
    from app.models import PasswordResetToken

    monkeypatch.setattr("app.api.routes.auth.secrets.token_urlsafe", lambda _=32: "fixed-reset-token-for-test")
    r = client.post("/api/auth/forgot-password", json={"email": "priya@lexandmarx.in"})
    assert r.status_code == 200
    assert "resetToken" not in r.json()

    expected_hash = hashlib.sha256(b"fixed-reset-token-for-test").hexdigest()
    with SessionLocal() as db:
        rec = db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == expected_hash).first()
        assert rec is not None and rec.used_at is None
    token = "fixed-reset-token-for-test"

    res = client.post("/api/auth/reset-password", json={"token": token, "newPassword": "NewAdvocate@123"})
    assert res.status_code == 204

    # Token cannot be reused
    assert client.post("/api/auth/reset-password", json={"token": token, "newPassword": "Another@123"}).status_code == 404
    # New password works
    assert client.post("/api/auth/login", json={"email": "priya@lexandmarx.in", "password": "NewAdvocate@123"}).status_code == 200


def test_send_email_with_mocked_smtp(client, admin, monkeypatch):
    from app.db.session import SessionLocal
    from app.models import Connection, NotificationLog
    from app.services.notify import send_email

    sent_messages = []

    class DummySMTP:
        def __init__(self, host, port, timeout=10):
            self.host, self.port = host, port
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def ehlo(self): pass
        def starttls(self): pass
        def login(self, u, p): pass
        def send_message(self, msg): sent_messages.append(msg)

    monkeypatch.setattr("app.services.notify.smtplib.SMTP", DummySMTP)
    conns = client.get("/api/connections", headers=admin).json()
    smtp_conn = next(c for c in conns if c["name"] == "Email notifications")
    client.put(f"/api/connections/{smtp_conn['id']}/settings", headers=admin,
               json={"values": {"host": "smtp.example.com", "port": "587", "username": "u", "password": "p", "fromEmail": "a@b.com", "useTls": "true"}})
    with SessionLocal() as db:
        c = db.get(Connection, smtp_conn["id"])
        c.status = "Connected"
        db.commit()
        assert send_email(db, "to@example.com", "Hello", "Body") is True
        log = db.query(NotificationLog).order_by(NotificationLog.id.desc()).first()
        assert log.status == "sent" and log.recipient == "to@example.com"
    assert len(sent_messages) == 1


def test_create_connection_ignores_client_status(client, admin):
    r = client.post(
        "/api/connections",
        headers=admin,
        json={"name": "Custom Provider", "description": "Test", "status": "Connected", "lastError": "fake"},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "Not connected"
    assert body["lastSuccessAt"] is None
    assert body["lastError"] == ""
    client.delete(f"/api/connections/{body['id']}", headers=admin)
