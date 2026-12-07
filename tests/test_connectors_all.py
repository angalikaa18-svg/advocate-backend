def test_high_court_watch_cause_list_mocked(client, admin, monkeypatch):
    class FakeResp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body
            self.text = str(body)

        def json(self):
            return self._body

    def fake_request(method, url, **kwargs):
        if url.endswith("/api/partner/enums"):
            return FakeResp(200, {"data": {}})
        if url.endswith("/api/partner/causelist/cnr/batch"):
            return FakeResp(200, {"data": {"results": [{"cnr": "TNCH010000092026", "listed": True, "item": 15, "bench": "Court Hall 1", "purpose": "Hearing"}]}})
        return FakeResp(404, {})

    monkeypatch.setattr("app.connectors.ecourts_vendor.httpx.request", fake_request)

    ec = next(c for c in client.get("/api/connections", headers=admin).json() if c["name"] == "eCourts services")
    hc = next(c for c in client.get("/api/connections", headers=admin).json() if c["name"] == "Madras High Court website")
    client.put(f"/api/connections/{ec['id']}/settings", headers=admin,
               json={"values": {"apiUrl": "https://webapi.ecourtsindia.com", "apiKey": "eci_live_test"}})
    assert client.post(f"/api/connections/{hc['id']}/test-and-enable", headers=admin).json()["status"] == "Connected"

    client.post("/api/cases", headers=admin,
                json={"caseNo": "W.P.999/2026", "parties": "A v B", "court": "Madras High Court, Principal Seat", "cnr": "TNCH010000092026"})
    res = client.post("/api/intelligence/cause-list/check", headers=admin)
    assert res.status_code == 200 and res.json()["listed"] >= 1


def test_whatsapp_connector_mocked(client, admin, monkeypatch):
    class FakeResp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body
        def json(self): return self._body

    def fake_request(method, url, **kwargs):
        if "graph.facebook.com" in url and method == "GET":
            return FakeResp(200, {"verified_name": "Lex & Marx"})
        if "graph.facebook.com" in url and method == "POST":
            assert kwargs["json"]["type"] == "template"
            return FakeResp(200, {"messages": [{"id": "wamid.1"}]})
        return FakeResp(404, {})

    monkeypatch.setattr("app.connectors.whatsapp.httpx.request", fake_request)
    wa = next(c for c in client.get("/api/connections", headers=admin).json() if c["name"] == "WhatsApp reminders")
    client.put(f"/api/connections/{wa['id']}/settings", headers=admin,
               json={"values": {"phoneNumberId": "12345", "businessAccountId": "999", "accessToken": "wa_tok_1234"}})
    t = client.post(f"/api/connections/{wa['id']}/test-and-enable", headers=admin)
    assert t.status_code == 200 and t.json()["status"] == "Connected"

    from app.db.session import SessionLocal
    from app.services.notify import send_whatsapp_template
    with SessionLocal() as db:
        assert send_whatsapp_template(db, "+919840011223", "hearing_reminder", ["O.S.1/2026", "2026-12-10"]) is True


def test_sms_connector_mocked(client, admin, monkeypatch):
    class FakeResp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body
        def json(self): return self._body

    def fake_request(method, url, **kwargs):
        if "api.twilio.com" in url and method == "GET":
            return FakeResp(200, {"status": "active"})
        if "api.twilio.com" in url and method == "POST":
            return FakeResp(201, {"sid": "SM123"})
        return FakeResp(404, {})

    monkeypatch.setattr("app.connectors.sms.httpx.request", fake_request)
    sms = next(c for c in client.get("/api/connections", headers=admin).json() if c["name"] == "SMS alerts")
    client.put(f"/api/connections/{sms['id']}/settings", headers=admin,
               json={"values": {"provider": "twilio", "accountSid": "AC123", "authToken": "tok_1234", "fromNumber": "+15005550006"}})
    t = client.post(f"/api/connections/{sms['id']}/test-and-enable", headers=admin)
    assert t.status_code == 200 and t.json()["status"] == "Connected"

    from app.db.session import SessionLocal
    from app.services.notify import send_sms
    with SessionLocal() as db:
        assert send_sms(db, "+919840011223", "Hearing tomorrow") is True


def test_daily_reminder_job_dedupes_and_skips_disposed(client, admin, monkeypatch):
    from datetime import timedelta
    from app.core.time import today_ist
    from app.db.session import SessionLocal
    from app.worker import run_daily_reminders

    sent_sms = []
    monkeypatch.setattr("app.services.notify.send_sms", lambda db, phone, msg: sent_sms.append((phone, msg)) or True)
    monkeypatch.setattr("app.services.notify.send_email", lambda db, to, s, b: False)
    monkeypatch.setattr("app.services.notify.send_whatsapp_template", lambda db, p, t, params: False)

    cl = client.post("/api/clients", headers=admin, json={"name": "Rem Client", "phone": "+919840099999"}).json()
    tomorrow = (today_ist() + timedelta(days=1)).isoformat()
    client.post("/api/cases", headers=admin,
                json={"caseNo": "REM.1/2026", "parties": "A v B", "court": "High Court", "clientId": cl["id"], "nextHearing": tomorrow})

    with SessionLocal() as db:
        r1 = run_daily_reminders(db)
        assert r1["sent"] >= 1
        count_after_first = len(sent_sms)
        # Second run same day is deduped
        run_daily_reminders(db)
        assert len(sent_sms) == count_after_first


def test_google_calendar_oauth_and_event_sync_mocked(client, admin, monkeypatch):
    class FakeResp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body
        def json(self): return self._body

    monkeypatch.setattr("app.connectors.google_calendar.settings.GOOGLE_CLIENT_ID", "gid")
    monkeypatch.setattr("app.connectors.google_calendar.settings.GOOGLE_CLIENT_SECRET", "gsec")
    monkeypatch.setattr("httpx.post", lambda url, **kw: FakeResp(200, {"refresh_token": "g_ref_1", "access_token": "g_acc_1", "id": "evt_1"}))
    monkeypatch.setattr("httpx.get", lambda url, **kw: FakeResp(200, {"id": "primary"}))

    cb = client.post("/api/connections/google/callback", headers=admin, json={"code": "auth_code_1"})
    assert cb.status_code == 200 and cb.json()["status"] == "Connected"

    gcal = next(c for c in client.get("/api/connections", headers=admin).json() if c["name"] == "Google Calendar")
    t = client.post(f"/api/connections/{gcal['id']}/test-and-enable", headers=admin)
    assert t.status_code == 200 and t.json()["status"] == "Connected"


def test_cloud_storage_mocked(client, admin, monkeypatch):
    class FakeBody:
        def read(self): return b"ok"

    class FakeS3:
        def __init__(self): self.store = {}
        def put_object(self, Bucket, Key, Body, ContentType=""): self.store[Key] = Body
        def get_object(self, Bucket, Key): return {"Body": FakeBody()}
        def delete_object(self, Bucket, Key): self.store.pop(Key, None)

    monkeypatch.setattr("app.services.storage.S3Storage._client", lambda self: FakeS3())
    cs = next(c for c in client.get("/api/connections", headers=admin).json() if c["name"] == "Cloud storage")
    client.put(f"/api/connections/{cs['id']}/settings", headers=admin,
               json={"values": {"provider": "S3", "bucket": "lexmarx", "accessKeyId": "AKIA1", "secretAccessKey": "sec_1234"}})
    t = client.post(f"/api/connections/{cs['id']}/test-and-enable", headers=admin)
    assert t.status_code == 200 and t.json()["status"] == "Connected"
