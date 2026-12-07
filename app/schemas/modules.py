from datetime import date, datetime
from typing import Literal

from pydantic import EmailStr, Field

from app.schemas.common import CamelModel

# ---- clients
class ClientIn(CamelModel):
    name: str = Field(min_length=1, max_length=200)
    client_type: Literal["Individual", "Company"] = "Individual"
    phone: str = Field(default="", max_length=40)
    email: EmailStr | Literal[""] = ""
    address: str = ""
    notes: str = ""


class ClientUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    client_type: Literal["Individual", "Company"] | None = None
    phone: str | None = Field(default=None, max_length=40)
    email: EmailStr | Literal[""] | None = None
    address: str | None = None
    notes: str | None = None


class ClientOut(ClientIn):
    id: int
    case_count: int = 0
    created_at: datetime


# ---- tasks
Priority = Literal["High", "Medium", "Low"]
TaskStatus = Literal["Open", "In progress", "Done"]


class TaskIn(CamelModel):
    title: str = Field(min_length=1, max_length=250)
    description: str = ""
    case_id: int | None = None
    assignee_id: int | None = None
    priority: Priority = "Medium"
    status: TaskStatus = "Open"
    due_date: date | None = None


class TaskUpdate(CamelModel):
    title: str | None = Field(default=None, min_length=1, max_length=250)
    description: str | None = None
    case_id: int | None = None
    assignee_id: int | None = None
    priority: Priority | None = None
    status: TaskStatus | None = None
    due_date: date | None = None


class TaskOut(TaskIn):
    id: int
    case_no: str = ""
    assignee: str = ""


# ---- hearings
HearingStatus = Literal["Scheduled", "Completed", "Adjourned", "Cancelled"]


class HearingIn(CamelModel):
    case_id: int
    hearing_date: date
    court: str = Field(default="", max_length=200)
    hearing_type: str = Field(default="Hearing", max_length=40)
    purpose: str = Field(default="", max_length=120)
    notes: str = ""
    outcome: str = ""
    status: HearingStatus = "Scheduled"
    reminder_days: int = Field(default=1, ge=0, le=30)


class HearingUpdate(CamelModel):
    hearing_date: date | None = None
    court: str | None = Field(default=None, max_length=200)
    hearing_type: str | None = Field(default=None, max_length=40)
    purpose: str | None = Field(default=None, max_length=120)
    notes: str | None = None
    outcome: str | None = None
    status: HearingStatus | None = None
    reminder_days: int | None = Field(default=None, ge=0, le=30)


class HearingOut(HearingIn):
    id: int
    case_no: str
    parties: str


# ---- notices
class NoticeIn(CamelModel):
    case_id: int | None = None
    title: str = Field(min_length=1, max_length=250)
    notice_type: Literal["Notice", "Order", "Office report", "Cause list"] = "Notice"
    court: str = Field(default="", max_length=200)
    summary: str = ""
    notice_date: date
    deadline: date | None = None
    status: Literal["Open", "Closed"] = "Open"


class NoticeUpdate(CamelModel):
    case_id: int | None = None
    title: str | None = Field(default=None, min_length=1, max_length=250)
    notice_type: Literal["Notice", "Order", "Office report", "Cause list"] | None = None
    court: str | None = None
    summary: str | None = None
    notice_date: date | None = None
    deadline: date | None = None
    status: Literal["Open", "Closed"] | None = None
    is_read: bool | None = None


class NoticeOut(NoticeIn):
    id: int
    case_no: str = ""
    is_read: bool


# ---- watch
class WatchIn(CamelModel):
    case_id: int


class WatchUpdateIn(CamelModel):
    status: Literal["Watching", "Paused"]


class WatchNoteIn(CamelModel):
    text: str = Field(min_length=1, max_length=2000)


class WatchNoteOut(WatchNoteIn):
    id: int
    created_at: datetime


class WatchOut(CamelModel):
    id: int
    case_id: int
    case_no: str
    parties: str
    court: str
    status: str
    last_checked: datetime | None = None
    last_update: str = ""


# ---- monitoring
class MonitoringIn(CamelModel):
    source: str = Field(min_length=1, max_length=200)
    scope: str = Field(default="", max_length=80)
    notes: str = ""


class MonitoringUpdate(CamelModel):
    source: str | None = Field(default=None, min_length=1, max_length=200)
    scope: str | None = None
    notes: str | None = None
    status: Literal["ok", "captcha", "failed", "not_started"] | None = None


class MonitoringOut(MonitoringIn):
    id: int
    status: str
    last_run: datetime | None = None


class MonitoringLogOut(CamelModel):
    id: int
    status: str
    message: str
    created_at: datetime


class CaptchaIn(CamelModel):
    code: str = Field(min_length=4, max_length=20)


class MonitoringSettings(CamelModel):
    frequency: Literal["hourly", "3h", "daily"] = "hourly"


# ---- intelligence
class JudgeIn(CamelModel):
    name: str = Field(min_length=1, max_length=160)
    court: str = Field(min_length=1, max_length=200)
    adjournment: float = Field(default=0, ge=0)
    disposal: int = Field(default=0, ge=0)


class JudgeOut(JudgeIn):
    id: int
    cases: int = 0


class CourtStatIn(CamelModel):
    court: str = Field(min_length=1, max_length=120)
    avg_days: int = Field(default=0, ge=0)


class CourtStatOut(CourtStatIn):
    id: int


class CauseListIn(CamelModel):
    list_date: date
    item: int = Field(ge=0)
    case_no: str = Field(min_length=1, max_length=80)
    parties: str = Field(min_length=1, max_length=400)
    bench: str = Field(min_length=1, max_length=60)
    purpose: str = Field(default="", max_length=80)


class CauseListOut(CauseListIn):
    id: int


# ---- connections
class ConnectionOut(CamelModel):
    id: int
    name: str
    description: str
    status: str
    last_sync: datetime | None = None
    last_success_at: datetime | None = None
    last_error: str = ""


class ConnectionIn(CamelModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    status: Literal["Not connected", "Saved (not verified)", "Connected", "Error"] = "Not connected"


# ---- documents
class DocumentOut(CamelModel):
    id: int
    case_id: int | None = None
    case_no: str = ""
    client_id: int | None = None
    client_name: str = ""
    doc_type: str
    filename: str
    content_type: str
    size: int
    uploaded_by: str = ""
    created_at: datetime


# ---- dashboard
class DashboardOut(CamelModel):
    office_cases: int
    active_matters: int
    upcoming_hearings: int
    need_date_review: int
    open_tasks: int
    unread_notices: int
    hearing_reminders: int
    court_connections: str
    upcoming: list[dict]
    recent_case_ids: list[int]
