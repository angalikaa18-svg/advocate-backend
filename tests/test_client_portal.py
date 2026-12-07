from datetime import date, timedelta

from app.core.rate_limit import login_limiter


def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['accessToken']}"}


def test_client_invite_flow(client, admin, monkeypatch):
    monkeypatch.setattr("app.api.routes.clients.secrets.token_urlsafe", lambda _=32: "fixed-invite-token-1")
    # Staff creates a client and invites them to the portal
    c = client.post("/api/clients", headers=admin, json={"name": "Invite Demo Client", "email": "invite.demo@example.com"}).json()
    case = client.post(
        "/api/cases",
        headers=admin,
        json={"caseNo": "C.S.505/2026", "parties": "Invite Demo Client v. State", "court": "Madras High Court, Principal Seat", "clientId": c["id"]},
    ).json()

    inv = client.post(f"/api/clients/{c['id']}/invite", headers=admin, json={})
    assert inv.status_code == 201, inv.text
    assert "token" not in inv.json() and "inviteUrl" not in inv.json()
    token = "fixed-invite-token-1"

    # Public invite info endpoint
    info = client.get(f"/api/auth/invite/{token}")
    assert info.status_code == 200
    assert info.json()["clientName"] == "Invite Demo Client"
    assert info.json()["email"] == "invite.demo@example.com"

    # Client accepts invite, sets password, and is immediately signed in
    accepted = client.post("/api/auth/accept-invite", json={"token": token, "password": "PortalUser@123"})
    assert accepted.status_code == 201, accepted.text
    body = accepted.json()
    assert body["user"]["role"] == "Client"
    assert body["user"]["clientId"] == c["id"]
    ch = {"Authorization": f"Bearer {body['accessToken']}"}

    # Invite token cannot be reused
    assert client.get(f"/api/auth/invite/{token}").status_code == 404
    assert client.post("/api/auth/accept-invite", json={"token": token, "password": "Another@123"}).status_code == 404

    # Invited client sees their own case
    cases = client.get("/api/cases", headers=ch).json()["items"]
    assert [x["id"] for x in cases] == [case["id"]]


def test_client_isolation_and_read_only(client, admin):
    devi = _login(client, "devi@client.lexandmarx.in", "Client@1234")
    praveen = _login(client, "praveen@client.lexandmarx.in", "Client@1234")

    devi_cases = client.get("/api/cases?page_size=50", headers=devi).json()["items"]
    praveen_cases = client.get("/api/cases?page_size=50", headers=praveen).json()["items"]
    assert len(devi_cases) >= 1
    assert len(praveen_cases) >= 1
    devi_ids = {c["id"] for c in devi_cases}
    praveen_ids = {c["id"] for c in praveen_cases}
    assert devi_ids.isdisjoint(praveen_ids)

    devi_cid = next(c["id"] for c in devi_cases if c["caseNo"] == "DVC.108/2024")
    praveen_cid = next(c["id"] for c in praveen_cases if c["caseNo"] == "Crl.R.C. 2280")

    # Cross-client access returns 404
    assert client.get(f"/api/cases/{praveen_cid}", headers=devi).status_code == 404
    assert client.get(f"/api/cases/{praveen_cid}/history", headers=devi).status_code == 404
    assert client.get(f"/api/cases/{praveen_cid}/parties", headers=devi).status_code == 404
    assert client.get(f"/api/hearings?case_id={praveen_cid}", headers=devi).status_code == 404
    assert client.get(f"/api/notices?case_id={praveen_cid}", headers=devi).status_code == 404
    assert client.get(f"/api/documents?case_id={praveen_cid}", headers=devi).status_code == 404

    # Documents isolation (upload doc on praveen's case, devi gets 404)
    doc = client.post(
        "/api/documents",
        headers=admin,
        data={"case_id": praveen_cid, "doc_type": "Order"},
        files={"file": ("order.pdf", b"%PDF-1.4 order", "application/pdf")},
    ).json()
    assert client.get(f"/api/documents/{doc['id']}/download", headers=praveen).status_code == 200
    assert client.get(f"/api/documents/{doc['id']}/download", headers=devi).status_code == 404
    client.delete(f"/api/documents/{doc['id']}", headers=admin)

    # Internal notes and tasks are hidden from clients
    history = client.get(f"/api/cases/{devi_cid}/history", headers=devi).json()
    assert not any(e["action"] == "Note" for e in history)
    assert client.get("/api/tasks", headers=devi).status_code == 403
    assert client.get("/api/clients", headers=devi).status_code == 403
    assert client.get("/api/dashboard", headers=devi).status_code == 403
    assert client.get("/api/users/options", headers=devi).status_code == 403

    # Read-only enforcement
    assert client.post("/api/cases", headers=devi, json={"caseNo": "X", "parties": "A v B", "court": "C"}).status_code == 403
    assert client.patch(f"/api/cases/{devi_cid}", headers=devi, json={"stage": "Arguments"}).status_code == 403
    assert client.delete(f"/api/cases/{devi_cid}", headers=devi).status_code == 403
    assert client.post(f"/api/cases/{devi_cid}/notes", headers=devi, json={"text": "Nope"}).status_code == 403


def test_staff_updates_case_client_sees_change(client, admin):
    devi = _login(client, "devi@client.lexandmarx.in", "Client@1234")
    devi_cid = next(c["id"] for c in client.get("/api/cases?page_size=50", headers=devi).json()["items"] if c["caseNo"] == "DVC.108/2024")

    new_date = (date.today() + timedelta(days=14)).isoformat()
    r = client.patch(f"/api/cases/{devi_cid}", headers=admin, json={"stage": "Arguments", "nextHearing": new_date})
    assert r.status_code == 200

    updated = client.get(f"/api/cases/{devi_cid}", headers=devi).json()
    assert updated["stage"] == "Arguments"
    assert updated["nextHearing"] == new_date


def test_password_change_and_login_rate_limiting(client, admin, monkeypatch):
    monkeypatch.setattr("app.api.routes.clients.secrets.token_urlsafe", lambda _=32: "fixed-invite-token-2")
    c = client.post("/api/clients", headers=admin, json={"name": "Pwd Rate Client", "email": "pwdrate@example.com"}).json()
    assert client.post(f"/api/clients/{c['id']}/invite", headers=admin, json={}).status_code == 201
    token = "fixed-invite-token-2"
    session = client.post("/api/auth/accept-invite", json={"token": token, "password": "InitialPass@1"}).json()
    headers = {"Authorization": f"Bearer {session['accessToken']}"}

    # Wrong current password -> 400
    assert client.post("/api/auth/change-password", headers=headers, json={"currentPassword": "WrongPass@1", "newPassword": "NewPass@123"}).status_code == 400
    # Valid change -> 204
    assert client.post("/api/auth/change-password", headers=headers, json={"currentPassword": "InitialPass@1", "newPassword": "NewPass@123"}).status_code == 204
    # Old password fails, new password works
    assert client.post("/api/auth/login", json={"email": "pwdrate@example.com", "password": "InitialPass@1"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "pwdrate@example.com", "password": "NewPass@123"}).status_code == 200

    # Rate limiting after 5 failed attempts
    login_limiter.reset()
    for _ in range(5):
        r = client.post("/api/auth/login", json={"email": "pwdrate@example.com", "password": "WrongPassword"})
        assert r.status_code == 401
    blocked = client.post("/api/auth/login", json={"email": "pwdrate@example.com", "password": "NewPass@123"})
    assert blocked.status_code == 429
    login_limiter.reset()
