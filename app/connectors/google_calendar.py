import httpx

from app.connectors.base import ConnectorError
from app.core.config import settings


class GoogleCalendarConnector:
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    CAL_BASE = "https://www.googleapis.com/calendar/v3"

    def __init__(self, refresh_token: str, calendar_id: str = "primary", timeout: float = 10.0):
        self.refresh_token = (refresh_token or "").strip()
        self.calendar_id = (calendar_id or "primary").strip()
        self.timeout = timeout

    def _access_token(self) -> str:
        if not self.refresh_token:
            raise ConnectorError("error", "Google Calendar is not connected.")
        resp = httpx.post(
            self.TOKEN_URL,
            data={
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "refresh_token": self.refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=self.timeout,
        )
        if resp.status_code in (400, 401):
            raise ConnectorError("revoked", "Google Calendar access was revoked or expired.")
        if resp.status_code >= 400:
            raise ConnectorError("error", f"Google token refresh failed ({resp.status_code}).")
        return resp.json().get("access_token", "")

    def test(self) -> dict:
        token = self._access_token()
        resp = httpx.get(
            f"{self.CAL_BASE}/calendars/{self.calendar_id}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=self.timeout,
        )
        if resp.status_code in (401, 403):
            raise ConnectorError("revoked", "Google Calendar access was revoked.")
        if resp.status_code >= 400:
            raise ConnectorError("error", f"Google Calendar error ({resp.status_code}).")
        return {"ok": True, "message": "Google Calendar connected."}

    def upsert_event(self, hearing, case) -> str:
        token = self._access_token()
        headers = {"Authorization": f"Bearer {token}"}
        body = {
            "summary": f"{case.case_no} - {hearing.hearing_type}",
            "description": f"{case.parties}\nCourt: {hearing.court or case.court}\nPurpose: {hearing.purpose}",
            "start": {"date": hearing.hearing_date.isoformat()},
            "end": {"date": hearing.hearing_date.isoformat()},
        }
        if hearing.event_id:
            resp = httpx.patch(
                f"{self.CAL_BASE}/calendars/{self.calendar_id}/events/{hearing.event_id}",
                headers=headers, json=body, timeout=self.timeout,
            )
            if resp.status_code < 400:
                return hearing.event_id
        resp = httpx.post(
            f"{self.CAL_BASE}/calendars/{self.calendar_id}/events",
            headers=headers, json=body, timeout=self.timeout,
        )
        if resp.status_code >= 400:
            raise ConnectorError("error", f"Failed to sync calendar event ({resp.status_code}).")
        return resp.json().get("id", "")

    def delete_event(self, event_id: str) -> None:
        if not event_id:
            return
        token = self._access_token()
        httpx.delete(
            f"{self.CAL_BASE}/calendars/{self.calendar_id}/events/{event_id}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=self.timeout,
        )
