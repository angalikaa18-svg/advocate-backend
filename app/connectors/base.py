from abc import ABC, abstractmethod


class ConnectorError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind  # "captcha" | "timeout" | "error"


class CourtConnector(ABC):
    @abstractmethod
    def fetch_case(self, cnr: str) -> dict:
        """Fetch normalized case data for a CNR.

        Returns a dict with:
          status: str | None
          stage: str | None
          next_hearing: date | None
          hearings: list[dict]  (hearing_date, purpose, outcome, status)
          orders: list[dict]    (title, notice_date, summary, notice_type)
        """
