import random
import time

import httpx

from app.connectors.base import ConnectorError


class WhatsAppConnector:
    BASE_URL = "https://graph.facebook.com/v20.0"

    def __init__(self, phone_number_id: str, access_token: str, timeout: float = 10.0):
        self.phone_number_id = (phone_number_id or "").strip()
        self.access_token = (access_token or "").strip()
        self.timeout = timeout

    def _request(self, method: str, path: str, **kwargs) -> dict:
        if not self.phone_number_id or not self.access_token:
            raise ConnectorError("error", "WhatsApp phoneNumberId and accessToken are required.")
        url = f"{self.BASE_URL}{path}"
        headers = {"Authorization": f"Bearer {self.access_token}", "Accept": "application/json"}
        for attempt in range(3):
            try:
                resp = httpx.request(method, url, headers=headers, timeout=self.timeout, **kwargs)
            except httpx.TimeoutException as exc:
                raise ConnectorError("timeout", f"WhatsApp request timed out: {exc}") from exc
            except httpx.HTTPError as exc:
                raise ConnectorError("error", f"WhatsApp network error: {exc}") from exc

            if resp.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep((0.5 * (2 ** attempt)) + random.uniform(0, 0.3))
                continue
            if resp.status_code in (401, 403):
                raise ConnectorError("error", "Invalid or inactive WhatsApp access token.")
            if resp.status_code >= 400:
                raise ConnectorError("error", f"WhatsApp API error ({resp.status_code}).")
            return resp.json()
        raise ConnectorError("error", "WhatsApp API request failed.")

    def test(self) -> dict:
        self._request("GET", f"/{self.phone_number_id}?fields=verified_name,display_phone_number")
        return {"ok": True, "message": "WhatsApp Cloud API connected."}

    def send_template(self, to_phone: str, template_name: str, body_params: list[str], language_code: str = "en") -> dict:
        payload = {
            "messaging_product": "whatsapp",
            "to": to_phone,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code},
                "components": [
                    {
                        "type": "body",
                        "parameters": [{"type": "text", "text": str(p)} for p in body_params],
                    }
                ],
            },
        }
        return self._request("POST", f"/{self.phone_number_id}/messages", json=payload)
