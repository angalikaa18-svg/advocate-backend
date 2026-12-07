import csv
import io
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy import false, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require
from app.api.pagination import PageParams, paginate
from app.db.session import get_db
from app.models import Case, CaseParty, Client, User
from app.schemas.case import (CaseCreate, CaseEventOut, CaseImportIn, CaseOption, CaseOut, CaseUpdate, PartyIn, PartyOut)
from app.schemas.common import CamelModel, Page
from app.services import case_service as svc

router = APIRouter(prefix="/cases", tags=["Cases"])
STATUSES = {"Not verified", "Pending", "Disposed"}


def get_case_or_404(db: Session, case_id: int, user: User | None = None) -> Case:
    case = db.get(Case, case_id)
    if not case or (user and user.role == "Client" and (not user.client_id or case.client_id != user.client_id)):
        raise HTTPException(404, "Case not found")
    return case


def check_links(db: Session, client_id, advocate_id):
    if client_id and not db.get(Client, client_id):
        raise HTTPException(422, "Selected client does not exist")
    if advocate_id and not db.get(User, advocate_id):
        raise HTTPException(422, "Selected advocate does not exist")


def build_query(q="", court="all", status="all", hearing="all", sort="recent", client_id=None):
    stmt = select(Case).options(joinedload(Case.client_obj), joinedload(Case.advocate_obj))
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Case.case_no.ilike(like), Case.parties.ilike(like), Case.ref.ilike(like), Case.cnr.ilike(like),
                              Case.court.ilike(like), Case.judge.ilike(like)))
    if court != "all":
        stmt = stmt.where(Case.court == court)
    if status == "active":
        stmt = stmt.where(Case.status != "Disposed")
    elif status in STATUSES:
        stmt = stmt.where(Case.status == status)
    if hearing == "upcoming":
        stmt = stmt.where(svc.upcoming_cond())
    elif hearing == "review":
        stmt = stmt.where(svc.review_cond())
    elif hearing == "none":
        stmt = stmt.where(Case.next_hearing.is_(None))
    if client_id:
        stmt = stmt.where(Case.client_id == client_id)
    if sort == "hearing":
        return stmt.order_by(Case.next_hearing.asc().nulls_last(), Case.id)
    if sort == "caseNo":
        return stmt.order_by(Case.case_no, Case.id)
    return stmt.order_by(Case.updated_at.desc(), Case.id.desc())


@router.get("", response_model=Page[CaseOut])
def list_cases(q: str = "", court: str = "all", status: str = "all", hearing: Literal["all", "upcoming", "review", "none"] = "all",
               sort: Literal["recent", "hearing", "caseNo"] = "recent", client_id: int | None = None,
               params: PageParams = Depends(), db: Session = Depends(get_db), user: User = Depends(require("cases.read"))):
    stmt = build_query(q, court, status, hearing, sort, client_id)
    if user.role == "Client":
        stmt = stmt.where(Case.client_id == user.client_id) if user.client_id else stmt.where(false())
    return paginate(db, stmt, params)


@router.get("/options", response_model=list[CaseOption])
def case_options(db: Session = Depends(get_db), user: User = Depends(require("cases.read"))):
    stmt = select(Case).order_by(Case.case_no)
    if user.role == "Client":
        stmt = stmt.where(Case.client_id == user.client_id) if user.client_id else stmt.where(false())
    return db.scalars(stmt).all()


@router.get("/courts", response_model=list[str])
def list_courts(db: Session = Depends(get_db), _=Depends(require("cases.read"))):
    return sorted({c for c in db.scalars(select(Case.court).distinct()).all() if c})


@router.post("", response_model=CaseOut, status_code=201)
def create_case(data: CaseCreate, db: Session = Depends(get_db), user=Depends(require("cases.write"))):
    check_links(db, data.client_id, data.advocate_id)
    if db.scalar(select(Case.id).where(Case.court == data.court, Case.case_no == data.case_no)):
        raise HTTPException(409, "A case with this court and case number already exists")
    values = data.model_dump()
    values["advocate_id"] = values["advocate_id"] or user.id
    case = Case(**values, office_list="Manual entry")
    db.add(case); db.flush()
    svc.ensure_hearing_for_date(db, case)
    svc.log_event(db, case.id, user, "Created", f"Case {case.case_no} added to the register")
    db.commit(); db.refresh(case)
    return case


@router.post("/import")
def import_cases(data: CaseImportIn, db: Session = Depends(get_db), user=Depends(require("cases.write"))):
    if len(data.rows) > 500:
        raise HTTPException(422, "CSV import is limited to 500 rows per upload")
    seen: set[tuple[str, str]] = set()
    errors: list[str] = []
    for idx, row in enumerate(data.rows, start=1):
        key = (row.court, row.case_no)
        if key in seen:
            errors.append(f"Row {idx}: duplicate ({row.court}, {row.case_no}) in file")
        elif db.scalar(select(Case.id).where(Case.court == row.court, Case.case_no == row.case_no)):
            errors.append(f"Row {idx}: ({row.court}, {row.case_no}) already exists")
        seen.add(key)
    if errors:
        raise HTTPException(409, "; ".join(errors[:10]))

    created = []
    for row in data.rows:
        case = Case(**row.model_dump(), office_list="CSV import", advocate_id=user.id)
        db.add(case); db.flush()
        svc.ensure_hearing_for_date(db, case)
        svc.log_event(db, case.id, user, "Created", "Imported from CSV")
        created.append(case.id)
    db.commit()
    return {"imported": len(created)}


@router.get("/{case_id}", response_model=CaseOut)
def get_case(case_id: int, db: Session = Depends(get_db), user: User = Depends(require("cases.read"))):
    return get_case_or_404(db, case_id, user)


@router.patch("/{case_id}", response_model=CaseOut)
def update_case(case_id: int, data: CaseUpdate, db: Session = Depends(get_db), user=Depends(require("cases.write"))):
    case = get_case_or_404(db, case_id)
    values = data.model_dump(exclude_unset=True)
    for required in ("case_no", "parties", "court", "status"):
        if required in values and values[required] is None:
            raise HTTPException(422, f"{required} cannot be empty")
    check_links(db, values.get("client_id"), values.get("advocate_id"))
    svc.apply_case_update(db, case, values, user)
    db.commit(); db.refresh(case)
    return case


@router.delete("/{case_id}", status_code=204)
def delete_case(case_id: int, db: Session = Depends(get_db), _=Depends(require("cases.delete"))):
    db.delete(get_case_or_404(db, case_id)); db.commit()


@router.post("/{case_id}/refresh")
def refresh_case(case_id: int, db: Session = Depends(get_db), user=Depends(require("cases.write"))):
    from app.connectors.base import ConnectorError
    from app.core.config import settings
    from app.worker import _daily_key, _get_int_setting, _inc_int_setting, _mark_case_checked, _recently_checked, get_ecourts_connector

    case = get_case_or_404(db, case_id)
    if case.status == "Disposed":
        return {"ok": False, "status": "SKIPPED", "message": "Disposed cases are skipped."}
    if not case.cnr.strip():
        return {"ok": False, "status": "ERROR", "message": "Case has no CNR."}
    if _recently_checked(db, case.id):
        return {"ok": False, "status": "SKIPPED", "message": "Checked recently; please wait before refreshing again."}
    if _get_int_setting(db, _daily_key()) >= settings.ECOURTS_MAX_CALLS_PER_DAY:
        return {"ok": False, "status": "ERROR", "message": "Daily eCourts call budget reached."}

    try:
        conn_impl = get_ecourts_connector(db)
        _inc_int_setting(db, _daily_key())
        _mark_case_checked(db, case.id)
        conn_impl.queue_refresh(case.cnr.strip())
        db.commit()
        return {"ok": True, "status": "PENDING", "message": "Refresh queued"}
    except ConnectorError as exc:
        db.commit()
        return {"ok": False, "status": "ERROR", "message": str(exc)}


@router.get("/{case_id}/refresh-status")
def refresh_case_status(case_id: int, db: Session = Depends(get_db), user=Depends(require("cases.write"))):
    from app.connectors.base import ConnectorError
    from app.worker import get_ecourts_connector, refresh_case_from_court

    case = get_case_or_404(db, case_id)
    if not case.cnr.strip():
        return {"ok": False, "status": "ERROR", "message": "Case has no CNR."}
    try:
        conn_impl = get_ecourts_connector(db)
        res = conn_impl.bulk_refresh_status([case.cnr.strip()])
        raw_status = str((res.get("data") or res).get("status") or "PENDING").upper()
        if raw_status == "COMPLETED":
            ok, msg = refresh_case_from_court(db, case, connector=conn_impl, user=user, enforce_interval=False)
            return {"ok": ok, "status": "COMPLETED" if ok else "ERROR", "message": "Completed" if ok else msg}
        if raw_status == "FAILED":
            return {"ok": False, "status": "FAILED", "message": "eCourts refresh failed."}
        return {"ok": True, "status": "PENDING", "message": "Refresh queued"}
    except ConnectorError as exc:
        return {"ok": False, "status": "ERROR", "message": str(exc)}


@router.get("/{case_id}/inspect-ecourts")
def inspect_ecourts_case(case_id: int, db: Session = Depends(get_db), user: User = Depends(require("cases.read"))):
    if user.role != "Admin":
        raise HTTPException(403, "Admin access required")
    import json
    import re
    from app.connectors.base import ConnectorError
    from app.worker import get_ecourts_connector

    case = get_case_or_404(db, case_id)
    if not case.cnr.strip():
        raise HTTPException(422, "Case has no CNR")
    try:
        raw = get_ecourts_connector(db).fetch_raw_case(case.cnr.strip())
    except ConnectorError as exc:
        raise HTTPException(502, str(exc))
    masked = re.sub(r"eci_live_[A-Za-z0-9_-]+", "eci_live_****", json.dumps(raw))
    return json.loads(masked)


@router.get("/{case_id}/history", response_model=list[CaseEventOut])
def case_history(case_id: int, db: Session = Depends(get_db), user: User = Depends(require("cases.read"))):
    events = get_case_or_404(db, case_id, user).events
    if user.role == "Client":
        return [e for e in events if e.action != "Note"]
    return events


class NoteIn(CamelModel):
    text: str = Field(min_length=1, max_length=2000)


@router.post("/{case_id}/notes", response_model=CaseEventOut, status_code=201)
def add_note(case_id: int, data: NoteIn, db: Session = Depends(get_db), user=Depends(require("cases.write"))):
    case = get_case_or_404(db, case_id)
    svc.log_event(db, case.id, user, "Note", data.text)
    db.commit(); db.refresh(case)
    return case.events[0]


# ---- parties (petitioner / respondent details)
@router.get("/{case_id}/parties", response_model=list[PartyOut])
def list_parties(case_id: int, db: Session = Depends(get_db), user: User = Depends(require("cases.read"))):
    return get_case_or_404(db, case_id, user).party_list


@router.post("/{case_id}/parties", response_model=PartyOut, status_code=201)
def add_party(case_id: int, data: PartyIn, db: Session = Depends(get_db), user=Depends(require("cases.write"))):
    case = get_case_or_404(db, case_id)
    party = CaseParty(case_id=case.id, **data.model_dump())
    db.add(party)
    svc.log_event(db, case.id, user, "Party added", f"{data.party_type}: {data.name}")
    db.commit(); db.refresh(party)
    return party


@router.delete("/{case_id}/parties/{party_id}", status_code=204)
def delete_party(case_id: int, party_id: int, db: Session = Depends(get_db), user=Depends(require("cases.write"))):
    party = db.get(CaseParty, party_id)
    if not party or party.case_id != case_id:
        raise HTTPException(404, "Party not found")
    svc.log_event(db, case_id, user, "Party removed", party.name)
    db.delete(party); db.commit()
