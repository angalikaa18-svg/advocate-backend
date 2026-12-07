import random
import time

import httpx

from app.connectors.base import ConnectorError


class SMSConnector:
    def __init__(self, provider: str, account_sid: str, auth_token: str, from_number: str, timeout: float = 10.0):
        self.provider = (provider or "twilio").strip().lower()
        self.account_sid = (account_sid or "").strip()
        self.auth_token = (auth_token or "").strip()
        self.from_number = (from_number or "").strip()
        self.timeout = timeout

    def _request(self, method: str, url: str, **kwargs) -> dict:
        for attempt in range(3):
            try:
                resp = httpx.request(method, url, timeout=self.timeout, **kwargs)
            except httpx.TimeoutException as exc:
                raise ConnectorError("timeout", f"SMS request timed out: {exc}") from exc
            except httpx.HTTPError as exc:
                raise ConnectorError("error", f"SMS network error: {exc}") from exc

            if resp.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep((0.5 * (2 ** attempt)) + random.uniform(0, 0.3))
                continue
            if resp.status_code in (401, 403):
                raise ConnectorError("error", "Invalid or inactive SMS credentials.")
            if resp.status_code >= 400:
                raise ConnectorError("error", f"SMS API error ({resp.status_code}).")
            return resp.json()
        raise ConnectorError("error", "SMS API request failed.")

    def test(self) -> dict:
        if not self.auth_token:
            raise ConnectorError("error", "SMS authToken is required.")
        if self.provider == "msg91":
            self._request("GET", "https://control.msg91.com/api/v5/user/getBalance", headers={"authkey": self.auth_token})
            return {"ok": True, "message": "MSG91 SMS connected."}
        if not self.account_sid:
            raise ConnectorError("error", "Twilio accountSid is required.")
        self._request(
            "GET",
            f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}.json",
            auth=(self.account_sid, self.auth_token),
        )
        return {"ok": True, "message": "Twilio SMS connected."}

    def send(self, to_phone: str, message: str) -> dict:
        if self.provider == "msg91":
            return self._request(
                "POST",
                "https://control.msg91.com/api/v5/flow/",
                headers={"authkey": self.auth_token},
                json={"sender": self.from_number, "mobiles": to_phone, "message": message},
            )
        return self._request(
            "POST",
            f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}/Messages.json",
            auth=(self.account_sid, self.auth_token),
            data={"To": to_phone, "From": self.from_number, "Body": message},
        )
