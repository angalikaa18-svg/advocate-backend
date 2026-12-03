from datetime import date, datetime
from typing import Literal

from pydantic import EmailStr, Field

from app.schemas.common import CamelModel

Status = Literal["Not verified", "Pending", "Disposed"]


class CaseBase(CamelModel):
    case_no: str = Field(min_length=1, max_length=80)
    case_type: str = Field(default="", max_length=30)
    parties: str = Field(min_length=1, max_length=400)
    court: str = Field(min_length=1, max_length=200)
    judge: str = Field(default="", max_length=160)
    ref: str = Field(default="", max_length=40)
    role: str = Field(default="", max_length=20)
    cnr: str = Field(default="", max_length=40)
    stage: str = Field(default="", max_length=60)
    status: Status = "Pending"
    next_hearing: date | None = None
    client_id: int | None = None
    advocate_id: int | None = None


class CaseCreate(CaseBase):
    pass


class CaseUpdate(CamelModel):
    case_no: str | None = Field(default=None, min_length=1, max_length=80)
    case_type: str | None = Field(default=None, max_length=30)
    parties: str | None = Field(default=None, min_length=1, max_length=400)
    court: str | None = Field(default=None, min_length=1, max_length=200)
    judge: str | None = Field(default=None, max_length=160)
    ref: str | None = Field(default=None, max_length=40)
    role: str | None = Field(default=None, max_length=20)
    cnr: str | None = Field(default=None, max_length=40)
    stage: str | None = Field(default=None, max_length=60)
    status: Status | None = None
    next_hearing: date | None = None
    client_id: int | None = None
    advocate_id: int | None = None


class CaseImportRow(CamelModel):
    case_no: str = Field(min_length=1, max_length=80)
    parties: str = Field(min_length=1, max_length=400)
    court: str = Field(default="Not recorded", max_length=200)
    ref: str = Field(default="", max_length=40)
    role: str = Field(default="", max_length=20)
    cnr: str = Field(default="", max_length=40)
    next_hearing: date | None = None
    stage: str = Field(default="", max_length=60)
    status: Status = "Not verified"


class CaseImportIn(CamelModel):
    rows: list[CaseImportRow] = Field(min_length=1, max_length=2000)


class CaseOut(CaseBase):
    id: int
    client: str = ""
    advocate: str = ""
    source: str
    office_list: str
    office_list_date: date | None = None
    check_date: date | None = None
    check_result: str
    created_at: datetime
    updated_at: datetime


class CaseOption(CamelModel):
    id: int
    case_no: str
    parties: str
    court: str


class CaseEventOut(CamelModel):
    id: int
    action: str
    detail: str
    user_name: str
    created_at: datetime


class PartyIn(CamelModel):
    name: str = Field(min_length=1, max_length=200)
    party_type: Literal["Petitioner", "Respondent", "Plaintiff", "Defendant", "Appellant", "Witness", "Other"] = "Petitioner"
    phone: str = Field(default="", max_length=40)
    email: EmailStr | Literal[""] = ""
    address: str = ""
    counsel: str = Field(default="", max_length=160)


class PartyOut(PartyIn):
    id: int
    case_id: int
