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
    assert d["officeCases"] == total == 38
    assert d["upcomingHearings"] == 0 and d["needDateReview"] == review == 38


def test_case_crud_history_and_hearing_sync(client, admin):
    future = (date.today() + timedelta(days=10)).isoformat()
    r = client.post("/api/cases", headers=admin, json={"caseNo": "O.S.999/2026", "parties": "A v. B", "court": "City Civil Court, Chennai", "nextHearing": future})
    assert r.status_code == 201, r.text
    case = r.json(); cid = case["id"]
    assert client.get("/api/dashboard", headers=admin).json()["upcomingHearings"] == 1
    hearings = client.get(f"/api/hearings?case_id={cid}", headers=admin).json()["items"]
    assert len(hearings) == 1 and hearings[0]["hearingDate"] == future
    # update + history
    r = client.patch(f"/api/cases/{cid}", headers=admin, json={"status": "Disposed"})
    assert r.json()["status"] == "Disposed"
    assert client.get("/api/dashboard", headers=admin).json()["upcomingHearings"] == 0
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
    cid = client.get("/api/cases?page_size=1", headers=admin).json()["items"][0]["id"]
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
    cid = client.get("/api/cases?page_size=1", headers=admin).json()["items"][0]["id"]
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
    cid = client.get("/api/cases?page_size=1", headers=admin).json()["items"][0]["id"]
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


def test_role_permissions(client, clerk_headers, admin):
    assert client.get("/api/cases", headers=clerk_headers).status_code == 200
    assert client.post("/api/cases", headers=clerk_headers, json={"caseNo": "X", "parties": "Y", "court": "Z"}).status_code == 403
    assert client.get("/api/users", headers=clerk_headers).status_code == 403
    assert client.post("/api/tasks", headers=clerk_headers, json={"title": "Clerk task"}).status_code == 201
    cid = client.get("/api/cases?page_size=1", headers=admin).json()["items"][0]["id"]
    assert client.delete(f"/api/cases/{cid}", headers=clerk_headers).status_code == 403
    matrix = client.get("/api/roles/permissions", headers=clerk_headers).json()
    assert matrix["rows"][0]["name"] == "View cases"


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
    assert [s["status"] for s in run].count("captcha") == 2
    cap = next(s for s in run if s["status"] == "captcha")
    assert client.post(f"/api/monitoring/{cap['id']}/solve-captcha", headers=admin, json={"code": "X7k9P"}).json()["status"] == "ok"
    assert client.put("/api/monitoring/settings", headers=admin, json={"frequency": "daily"}).json()["frequency"] == "daily"
    conn = client.get("/api/connections", headers=admin).json()[0]
    assert client.post(f"/api/connections/{conn['id']}/connect", headers=admin).json()["status"] == "Connected"
    assert len(client.get("/api/intelligence/judges", headers=admin).json()) == 5
    assert len(client.get("/api/intelligence/court-stats", headers=admin).json()) == 5
    assert len(client.get("/api/intelligence/cause-list?bench=Court Hall 3", headers=admin).json()) == 2
    cid = client.get("/api/cases?q=Crl.R.C. 2280", headers=admin).json()["items"][0]["id"]
    w = client.get("/api/watch", headers=admin).json()
    assert any(x["caseId"] == cid for x in w)
    assert client.post("/api/watch", headers=admin, json={"caseId": cid}).status_code == 409
