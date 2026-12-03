def test_connection_settings_encryption_and_test(client, admin, clerk_headers):
    conns = client.get("/api/connections", headers=admin).json()
    smtp_conn = next(c for c in conns if c["name"] == "Email notifications")
    sms_conn = next(c for c in conns if c["name"] == "SMS alerts")

    # Non-admin cannot access settings or test
    assert client.get(f"/api/connections/{smtp_conn['id']}/settings", headers=clerk_headers).status_code == 403
    assert client.put(f"/api/connections/{smtp_conn['id']}/settings", headers=clerk_headers, json={"values": {}}).status_code == 403
    assert client.post(f"/api/connections/{smtp_conn['id']}/test", headers=clerk_headers).status_code == 403

    # Admin saves SMTP settings; secret is masked to last 4 chars
    saved = client.put(
        f"/api/connections/{smtp_conn['id']}/settings",
        headers=admin,
        json={"values": {"host": "127.0.0.1", "port": "59999", "username": "u", "password": "my-super-secret-9876", "fromEmail": "a@b.com", "useTls": "false"}},
    )
    assert saved.status_code == 200
    assert saved.json()["values"]["password"] == "••••9876"
    assert "my-super-secret-9876" not in saved.text

    # Real SMTP test fails on closed port and sets status to Setup required
    tested = client.post(f"/api/connections/{smtp_conn['id']}/test", headers=admin)
    assert tested.status_code == 200
    assert tested.json()["ok"] is False
    assert tested.json()["status"] == "Setup required"

    # Unimplemented provider returns not supported yet
    sms_test = client.post(f"/api/connections/{sms_conn['id']}/test", headers=admin)
    assert sms_test.status_code == 200
    assert sms_test.json()["ok"] is False
    assert "not supported yet" in sms_test.json()["message"].lower()


def test_forgot_and_reset_password(client):
    r = client.post("/api/auth/forgot-password", json={"email": "priya@lexandmarx.in"})
    assert r.status_code == 200
    token = r.json()["resetToken"]
    assert token

    res = client.post("/api/auth/reset-password", json={"token": token, "newPassword": "NewAdvocate@123"})
    assert res.status_code == 204

    # Token cannot be reused
    assert client.post("/api/auth/reset-password", json={"token": token, "newPassword": "Another@123"}).status_code == 404
    # New password works
    assert client.post("/api/auth/login", json={"email": "priya@lexandmarx.in", "password": "NewAdvocate@123"}).status_code == 200
