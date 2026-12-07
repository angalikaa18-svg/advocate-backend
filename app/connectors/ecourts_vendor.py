import logging
import random
import time
from datetime import date

import httpx

from app.connectors.base import ConnectorError, CourtConnector

logger = logging.getLogger("lexmarx.ecourts")


def _parse_date(val) -> date | None:
    if not val:
        return None
    if isinstance(val, date):
        return val
    try:
        return date.fromisoformat(str(val)[:10])
    except ValueError:
        return None


def _map_status(raw: str | None) -> str | None:
    if not raw:
        return None
    up = raw.strip().upper()
    if up == "PENDING":
        return "Pending"
    if up == "DISPOSED":
        return "Disposed"
    return None


class ECourtsVendorConnector(CourtConnector):
    def __init__(self, api_url: str, api_key: str, timeout: float = 15.0):
        self.api_url = (api_url or "https://webapi.ecourtsindia.com").rstrip("/")
        self.api_key = api_key or ""
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Accept": "application/json"}

    def _request(self, method: str, path: str, **kwargs) -> dict:
        if not self.api_url or not self.api_key:
            raise ConnectorError("error", "eCourts apiUrl and apiKey are not configured.")

        url = f"{self.api_url}{path}"
        for attempt in range(3):
            try:
                resp = httpx.request(method, url, headers=self._headers(), timeout=self.timeout, **kwargs)
            except httpx.TimeoutException as exc:
                raise ConnectorError("timeout", f"eCourts request timed out: {exc}") from exc
            except httpx.HTTPError as exc:
                raise ConnectorError("error", f"eCourts network error: {exc}") from exc

            if resp.status_code == 429:
                if attempt < 2:
                    time.sleep((0.5 * (2 ** attempt)) + random.uniform(0, 0.3))
                    continue
                self._log_error(resp)
                raise ConnectorError("error", "eCourts rate limit reached (429).")

            if resp.status_code >= 400:
                self._log_error(resp)
                if resp.status_code in (401, 403):
                    raise ConnectorError("error", "Invalid or inactive API key")
                if resp.status_code == 402:
                    raise ConnectorError("credits", "Insufficient credits")
                if resp.status_code == 404:
                    raise ConnectorError("not_indexed", "Record not indexed yet")
                raise ConnectorError("error", f"eCourts API error ({resp.status_code})")

            return resp.json()

        raise ConnectorError("error", "eCourts rate limit reached (429).")

    def _log_error(self, resp: httpx.Response) -> None:
        try:
            body = resp.json()
            req_id = (body.get("meta") or {}).get("request_id", "")
            err = body.get("error") or {}
            logger.warning(
                "eCourts API error status=%s code=%s request_id=%s message=%s",
                resp.status_code,
                err.get("code", ""),
                req_id,
                err.get("message", ""),
            )
        except Exception:
            logger.warning("eCourts API error status=%s", resp.status_code)

    def test(self) -> dict:
        """FREE endpoint: GET /api/partner/enums."""
        self._request("GET", "/api/partner/enums")
        return {"ok": True, "message": "eCourts Partner API connected."}

    def fetch_raw_case(self, cnr: str) -> dict:
        return self._request("GET", f"/api/partner/case/{cnr}")

    def fetch_case(self, cnr: str) -> dict:
        raw = self.fetch_raw_case(cnr)
        ccd = (raw.get("data") or {}).get("courtCaseData") or {}
        orders = []
        for o in ccd.get("judgmentOrders") or []:
            orders.append({
                "title": o.get("orderType") or "Order",
                "notice_date": _parse_date(o.get("orderDate")) or date.today(),
                "summary": o.get("orderUrl", ""),
                "notice_type": "Order",
            })
        return {
            "status": _map_status(ccd.get("caseStatus")),
            "stage": None,
            "next_hearing": None,
            "hearings": [],
            "orders": orders,
        }

    def queue_refresh(self, cnr: str) -> dict:
        return self._request("POST", f"/api/partner/case/{cnr}/refresh")

    def bulk_refresh(self, cnrs: list[str]) -> dict:
        return self._request("POST", "/api/partner/case/bulk-refresh", json=cnrs[:50])

    def bulk_refresh_status(self, payload: dict | list) -> dict:
        return self._request("POST", "/api/partner/case/bulk-refresh-status", json=payload)

    def check_cause_list(self, cnrs: list[str]) -> dict:
        return self._request("POST", "/api/partner/causelist/cnr/batch", json={"cnrs": cnrs[:100]})
