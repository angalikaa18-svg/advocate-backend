from datetime import date, timedelta

from app.connectors.base import ConnectorError, CourtConnector
from app.core.config import settings
from app.db.session import SessionLocal
from app.models import Case, Connection, Hearing, MonitoringSource, Notice
from app.worker import refresh_case_from_court, run_court_sync


class FakeConnector(CourtConnector):
    def __init__(self, payload=None, error: ConnectorError | None = None):
        self.payload = payload
        self.error = error
        self.calls = 0

    def fetch_case(self, cnr: str) -> dict:
        self.calls += 1
        if self.error:
            raise self.error
        return self.payload


def test_ecourts_worker_idempotent_and_honest_status(client, admin, monkeypatch):
    future = date.today() + timedelta(days=7)
    r = client.post(
        "/api/cases",
        headers=admin,
        json={"caseNo": "EC.1/2026", "parties": "A v B", "court": "High Court", "cnr": "TNCH010000012026"},
    )
    assert r.status_code == 201
    cid = r.json()["id"]

    conn_impl = FakeConnector(
        payload={
            "status": "Pending",
            "stage": "Arguments",
            "next_hearing": future,
            "hearings": [{"hearing_date": future, "purpose": "Arguments", "outcome": "", "status": "Scheduled"}],
            "orders": [{"title": "Interim stay", "notice_date": date.today(), "summary": "Stay granted", "notice_type": "Order"}],
        }
    )

    with SessionLocal() as db:
        case = db.get(Case, cid)
        ok, _ = refresh_case_from_court(db, case, connector=conn_impl)
        assert ok is True
        # Second run is idempotent (no duplicate hearings or notices)
        ok2, _ = refresh_case_from_court(db, case, connector=conn_impl)
        assert ok2 is True
        assert db.query(Hearing).filter(Hearing.case_id == cid).count() == 1
        assert db.query(Notice).filter(Notice.case_id == cid).count() == 1

        ec = db.query(Connection).filter(Connection.name == "eCourts services").first()
        assert ec.status == "Connected" and ec.last_error == ""
        ms = db.query(MonitoringSource).order_by(MonitoringSource.id).first()
        assert ms.status == "ok"

        # Failure sets Error and last_error without crashing
        bad = FakeConnector(error=ConnectorError("timeout", "Vendor timed out"))
        ok3, msg3 = refresh_case_from_court(db, case, connector=bad)
        assert ok3 is False and "timed out" in msg3.lower()
        ec = db.query(Connection).filter(Connection.name == "eCourts services").first()
        assert ec.status == "Error" and "timed out" in ec.last_error.lower()

    # Budget limit stops run_court_sync
    monkeypatch.setattr(settings, "ECOURTS_MAX_CALLS_PER_DAY", 0)
    with SessionLocal() as db:
        res = run_court_sync(db, connector=conn_impl)
        assert res["calls"] == 0


def test_ecourts_partner_api_mocked_http(client, admin, monkeypatch):
    class FakeResp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body
            self.text = str(body)

        def json(self):
            return self._body

    calls = []

    def fake_request(method, url, **kwargs):
        calls.append((method, url))
        if url.endswith("/api/partner/enums"):
            return FakeResp(200, {"data": {"caseTypes": ["O.S."]}})
        if url.endswith("/refresh"):
            return FakeResp(200, {"data": {"status": "PENDING"}})
        if url.endswith("/bulk-refresh-status"):
            return FakeResp(200, {"data": {"status": "COMPLETED"}})
        if "/api/partner/case/" in url:
            return FakeResp(200, {
                "data": {"courtCaseData": {
                    "cnr": "TNCH010000022026",
                    "caseStatus": "PENDING",
                    "judgmentOrders": [{"orderDate": "2026-12-01", "orderType": "Interim Order", "orderUrl": "ord1.pdf"}],
                }},
                "meta": {"request_id": "req_123"},
            })
        return FakeResp(404, {"error": {"code": "NOT_FOUND", "message": "Not found"}})

    monkeypatch.setattr("app.connectors.ecourts_vendor.httpx.request", fake_request)

    ec = next(c for c in client.get("/api/connections", headers=admin).json() if c["name"] == "eCourts services")
    client.put(f"/api/connections/{ec['id']}/settings", headers=admin,
               json={"values": {"apiUrl": "https://webapi.ecourtsindia.com", "apiKey": "eci_live_testkey1234"}})
    t = client.post(f"/api/connections/{ec['id']}/test-and-enable", headers=admin)
    assert t.status_code == 200 and t.json()["status"] == "Connected"

    # Case + Inspect (Admin-only) + Refresh now + Refresh status
    cid = client.post("/api/cases", headers=admin,
                      json={"caseNo": "EC.2/2026", "parties": "A v B", "court": "High Court", "cnr": "TNCH010000022026"}).json()["id"]
    adv_tok = client.post("/api/auth/login", json={"email": "priya@lexandmarx.in", "password": "Advocate@123"}).json()["accessToken"]
    assert client.get(f"/api/cases/{cid}/inspect-ecourts", headers={"Authorization": f"Bearer {adv_tok}"}).status_code == 403
    insp = client.get(f"/api/cases/{cid}/inspect-ecourts", headers=admin)
    assert insp.status_code == 200 and insp.json()["data"]["courtCaseData"]["cnr"] == "TNCH010000022026"

    q = client.post(f"/api/cases/{cid}/refresh", headers=admin)
    assert q.status_code == 200 and q.json()["status"] == "PENDING"
    st = client.get(f"/api/cases/{cid}/refresh-status", headers=admin)
    assert st.status_code == 200 and st.json()["status"] == "COMPLETED"
