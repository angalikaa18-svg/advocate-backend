from app.core.security import create_access_token


def test_register_pending_approval_and_rejection(client, admin):
    # Public registration creates an inactive pending user
    reg = client.post("/api/auth/register", json={"name": "Pending User", "email": "pending@example.com", "password": "PendingPass@1"})
    assert reg.status_code == 201, reg.text
    uid = reg.json()["id"]
    assert reg.json()["status"] == "pending"
    assert reg.json()["isActive"] is False

    # Pending user cannot log in
    login_res = client.post("/api/auth/login", json={"email": "pending@example.com", "password": "PendingPass@1"})
    assert login_res.status_code == 403

    # Even with a forged/issued token, pending user is blocked from every data endpoint
    tok, _, _ = create_access_token(uid, "Clerk")
    ph = {"Authorization": f"Bearer {tok}"}
    assert client.get("/api/cases", headers=ph).status_code == 401
    assert client.get("/api/dashboard", headers=ph).status_code == 401
    assert client.get("/api/clients", headers=ph).status_code == 401

    # Admin approves and assigns Advocate role
    app_res = client.post(f"/api/users/{uid}/approve", headers=admin, json={"role": "Advocate"})
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "active"
    assert app_res.json()["isActive"] is True
    assert app_res.json()["role"] == "Advocate"

    # Now user can log in and access data
    ok_login = client.post("/api/auth/login", json={"email": "pending@example.com", "password": "PendingPass@1"})
    assert ok_login.status_code == 200
    ah = {"Authorization": f"Bearer {ok_login.json()['accessToken']}"}
    assert client.get("/api/cases", headers=ah).status_code == 200

    # Second registration rejected by Admin
    reg2 = client.post("/api/auth/register", json={"name": "Rejected User", "email": "rejected@example.com", "password": "RejectPass@1"})
    assert reg2.status_code == 201
    uid2 = reg2.json()["id"]
    rej = client.post(f"/api/users/{uid2}/reject", headers=admin)
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"
    assert rej.json()["isActive"] is False
    assert client.post("/api/auth/login", json={"email": "rejected@example.com", "password": "RejectPass@1"}).status_code == 403
