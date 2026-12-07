from datetime import date, timedelta


def test_auth_required(client):
    assert client.get("/api/cases").status_code == 401
    assert client.get("/api/dashboard").status_code == 401


def test_login_failures(client):
    assert client.post("/api/auth/login", json={"email": "admin@lexandmarx.in", "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "selvi@lexandmarx.in", "password": "Clerk@12345"}).status_code == 403  # deactivated


def test_dashboard_matches_database(client, admin):
    d = client.get("/api/dashboard", headers=admin).json()
    total = client.get("/api/cases?page_size=1", headers=admin).json()["total"]
    review = client.get("/api/cases?hearing=review&page_size=1", headers=admin).json()["total"]
    reminders = client.get("/api/hearings/reminders", headers=admin).json()
    assert d["officeCases"] == total == 38
    assert d["upcomingHearings"] >= 1
    assert d["needDateReview"] == review
    assert d["hearingReminders"] == len(reminders)


def test_case_crud_history_and_hearing_sync(client, admin):
    future = (date.today() + timedelta(days=10)).isoformat()
    r = client.post("/api/cases", headers=admin, json={"caseNo": "O.S.999/2026", "parties": "A v. B", "court": "City Civil Court, Chennai", "nextHearing": future})
    assert r.status_code == 201, r.text
    # duplicate (court, case_no) returns 409
    assert client.post("/api/cases", headers=admin, json={"caseNo": "O.S.999/2026", "parties": "A v. B", "court": "City Civil Court, Chennai"}).status_code == 409
    case = r.json(); cid = case["id"]
    assert client.get("/api/dashboard", headers=admin).json()["upcomingHearings"] >= 2
    hearings = client.get(f"/api/hearings?case_id={cid}", headers=admin).json()["items"]
    assert len(hearings) == 1 and hearings[0]["hearingDate"] == future
    # update + history
    r = client.patch(f"/api/cases/{cid}", headers=admin, json={"status": "Disposed"})
    assert r.json()["status"] == "Disposed"
    history = client.get(f"/api/cases/{cid}/history", headers=admin).json()
    assert any("Status" in h["detail"] for h in history)
    # validation
    assert client.post("/api/cases", headers=admin, json={"caseNo": "", "parties": "x", "court": "y"}).status_code == 422
    assert client.patch(f"/api/cases/{cid}", headers=admin, json={"status": "Bogus"}).status_code == 422
    assert client.delete(f"/api/cases/{cid}", headers=admin).status_code == 204
    assert client.get(f"/api/cases/{cid}", headers=admin).status_code == 404


def test_search_filter_sort_pagination(client, admin):
    r = client.get("/api/cases?q=DVC.108&page_size=5", headers=admin).json()
    assert r["total"] == 1 and r["items"][0]["caseNo"] == "DVC.108/2024"
    page2 = client.get("/api/cases?page=2&page_size=10", headers=admin).json()
    assert page2["page"] == 2 and len(page2["items"]) == 10 and page2["total"] >= 38
    assert client.get("/api/cases?status=Pending&page_size=100", headers=admin).json()["total"] > 0
    items = client.get("/api/cases?sort=caseNo&page_size=100", headers=admin).json()["items"]
    assert [c["caseNo"] for c in items] == sorted(c["caseNo"] for c in items)


def test_hearing_crud_and_reminders(client, admin):
    cid = client.post("/api/cases", headers=admin, json={"caseNo": "HRG.1/2026", "parties": "A v B", "court": "High Court"}).json()["id"]
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    r = client.post("/api/hearings", headers=admin, json={"caseId": cid, "hearingDate": tomorrow, "purpose": "Evidence", "reminderDays": 2})
    assert r.status_code == 201
    hid = r.json()["id"]
    assert any(h["id"] == hid for h in client.get("/api/hearings/reminders", headers=admin).json())
    assert client.get(f"/api/cases/{cid}", headers=admin).json()["nextHearing"] == tomorrow
    client.patch(f"/api/hearings/{hid}", headers=admin, json={"status": "Completed", "outcome": "Adjourned"})
    assert client.delete(f"/api/hearings/{hid}", headers=admin).status_code == 204
    assert client.post("/api/hearings", headers=admin, json={"caseId": 999999, "hearingDate": tomorrow}).status_code == 422


def test_tasks_clients_notices(client, admin):
    cid = client.post("/api/cases", headers=admin, json={"caseNo": "TSK.1/2026", "parties": "A v B", "court": "High Court"}).json()["id"]
    t = client.post("/api/tasks", headers=admin, json={"title": "Test task", "caseId": cid, "dueDate": "2026-12-31", "priority": "High"}).json()
    assert t["caseNo"] and t["status"] == "Open"
    assert client.patch(f"/api/tasks/{t['id']}", headers=admin, json={"status": "Done"}).json()["status"] == "Done"
    assert client.get("/api/tasks?show=done&q=Test task", headers=admin).json()["total"] == 1
    assert client.delete(f"/api/tasks/{t['id']}", headers=admin).status_code == 204
    c = client.post("/api/clients", headers=admin, json={"name": "New Client", "email": "nc@example.com"}).json()
    client.patch(f"/api/cases/{cid}", headers=admin, json={"clientId": c["id"]})
    assert client.get(f"/api/clients/{c['id']}", headers=admin).json()["caseCount"] == 1
    assert client.post("/api/clients", headers=admin, json={"name": "Bad", "email": "not-an-email"}).status_code == 422
    n = client.post("/api/notices", headers=admin, json={"title": "N1", "noticeDate": "2026-11-30", "caseId": cid}).json()
    assert n["isRead"] is False
    assert client.patch(f"/api/notices/{n['id']}", headers=admin, json={"isRead": True}).json()["isRead"] is True


def test_documents_upload_download_security(client, admin):
    cid = client.post("/api/cases", headers=admin, json={"caseNo": "DOC.1/2026", "parties": "A v B", "court": "High Court"}).json()["id"]
    r = client.post("/api/documents", headers=admin, data={"case_id": cid, "doc_type": "Petition"}, files={"file": ("petition.pdf", b"%PDF-1.4 test", "application/pdf")})
    assert r.status_code == 201, r.text
    doc = r.json()
    dl = client.get(f"/api/documents/{doc['id']}/download", headers=admin)
    assert dl.status_code == 200 and dl.content == b"%PDF-1.4 test"
    assert client.get(f"/api/documents/{doc['id']}/download").status_code == 401
    bad = client.post("/api/documents", headers=admin, data={"case_id": cid}, files={"file": ("virus.exe", b"MZ", "application/octet-stream")})
    assert bad.status_code == 415
    assert client.post("/api/documents", headers=admin, files={"file": ("a.pdf", b"x", "application/pdf")}).status_code == 422
    assert client.delete(f"/api/documents/{doc['id']}", headers=admin).status_code == 204


def test_document_xss_prevention(client, admin):
    cid = client.post("/api/cases", headers=admin, json={"caseNo": "XSS.1/2026", "parties": "A v B", "court": "High Court"}).json()["id"]
    up = client.post(
        "/api/documents",
        headers=admin,
        data={"case_id": cid, "doc_type": "Other"},
        files={"file": ("x.txt", b"<script>alert(1)</script>", "text/html")},
    )
    assert up.status_code == 201, up.text
    doc = up.json()
    assert doc["contentType"].startswith("text/plain")
    dl = client.get(f"/api/documents/{doc['id']}/download?inline=true", headers=admin)
    assert dl.status_code == 200
    assert dl.headers["content-type"].startswith("text/plain")
    assert dl.headers["content-disposition"].startswith("attachment")
    assert dl.headers["x-content-type-options"] == "nosniff"
    assert dl.headers["content-security-policy"] == "sandbox"


def test_role_permissions(client, clerk_headers, admin):
    assert client.get("/api/cases", headers=clerk_headers).status_code == 200
    assert client.post("/api/cases", headers=clerk_headers, json={"caseNo": "X", "parties": "Y", "court": "Z"}).status_code == 403
    assert client.get("/api/users", headers=clerk_headers).status_code == 403
    assert client.post("/api/tasks", headers=clerk_headers, json={"title": "Clerk task"}).status_code == 201
    cid = client.get("/api/cases?page_size=1", headers=admin).json()["items"][0]["id"]
    assert client.delete(f"/api/cases/{cid}", headers=clerk_headers).status_code == 403
    matrix = client.get("/api/roles/permissions", headers=clerk_headers).json()
    assert matrix["rows"][0]["name"] == "View cases"


def test_role_permissions_persist_across_restart(client, admin, clerk_headers):
    from app.core.permissions import DEFAULT_ROLE_PERMS, ROLE_PERMS, invalidate_perms_cache

    # Grant cases.write to Clerk
    r = client.put("/api/roles/permissions", headers=admin, json={"role": "Clerk", "perm": "cases.write", "enabled": True})
    assert r.status_code == 200

    # Simulate process restart: reset in-memory ROLE_PERMS to defaults and clear cache
    for role, perms in DEFAULT_ROLE_PERMS.items():
        ROLE_PERMS[role] = set(perms)
    invalidate_perms_cache()

    # Clerk should still have cases.write via DB reload
    created = client.post("/api/cases", headers=clerk_headers, json={"caseNo": "PERM.1/2026", "parties": "A v B", "court": "High Court"})
    assert created.status_code == 201
    client.delete(f"/api/cases/{created.json()['id']}", headers=admin)

    # Restore Clerk permissions
    client.put("/api/roles/permissions", headers=admin, json={"role": "Clerk", "perm": "cases.write", "enabled": False})


def test_user_management_and_logout(client, admin):
    users = client.get("/api/users", headers=admin).json()
    me = next(u for u in users if u["email"] == "admin@lexandmarx.in")
    assert client.patch(f"/api/users/{me['id']}", headers=admin, json={"isActive": False}).status_code == 400
    assert client.post("/api/users", headers=admin, json={"name": "Dup", "email": "admin@lexandmarx.in", "password": "Password@1"}).status_code == 409
    assert client.post("/api/users", headers=admin, json={"name": "Weak", "email": "w@x.in", "password": "123"}).status_code == 422
    r = client.post("/api/auth/login", json={"email": "priya@lexandmarx.in", "password": "Advocate@123"}).json()
    h = {"Authorization": f"Bearer {r['accessToken']}"}
    assert client.get("/api/auth/me", headers=h).status_code == 200
    assert client.post("/api/auth/logout", headers=h).status_code == 204
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_monitoring_watch_connections_intelligence(client, admin):
    assert len(client.get("/api/monitoring", headers=admin).json()) == 6
    run = client.post("/api/monitoring/run", headers=admin).json()
    assert all(s["status"] == "not_started" for s in run)
    assert client.put("/api/monitoring/settings", headers=admin, json={"frequency": "daily"}).json()["frequency"] == "daily"
    conn = client.get("/api/connections", headers=admin).json()[0]
    assert conn["status"] == "Not connected"
    assert client.post(f"/api/connections/{conn['id']}/connect", headers=admin).status_code in (404, 405)
    assert len(client.get("/api/intelligence/judges", headers=admin).json()) == 5
    assert len(client.get("/api/intelligence/court-stats", headers=admin).json()) == 5
    assert len(client.get("/api/intelligence/cause-list?bench=Court Hall 3", headers=admin).json()) == 2
    cid = client.get("/api/cases?q=Crl.R.C. 2280", headers=admin).json()["items"][0]["id"]
    w = client.get("/api/watch", headers=admin).json()
    assert any(x["caseId"] == cid for x in w)
    assert client.post("/api/watch", headers=admin, json={"caseId": cid}).status_code == 409


def test_today_ist_uses_asia_kolkata(monkeypatch):
    from datetime import date, datetime, timezone
    from app.core import time as time_mod

    frozen_utc = datetime(2026, 12, 1, 20, 0, 0, tzinfo=timezone.utc)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return frozen_utc.astimezone(tz) if tz else frozen_utc

    monkeypatch.setattr(time_mod, "datetime", FrozenDateTime)
    assert time_mod.today_ist() == date(2026, 12, 2)
