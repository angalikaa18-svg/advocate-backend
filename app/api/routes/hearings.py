from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, false, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require
from app.api.pagination import PageParams, paginate
from app.db.session import get_db
from app.models import Case, Hearing, User
from app.schemas.common import Page
from app.schemas.modules import HearingIn, HearingOut, HearingUpdate
from app.services import case_service as svc

router = APIRouter(prefix="/hearings", tags=["Hearing diary"])
STAGES = {"Filing", "Notice", "Appearance", "Written statement", "Issues", "Evidence", "Arguments", "Judgment", "Execution", "Appeal"}


def get_or_404(db: Session, hearing_id: int) -> Hearing:
    h = db.get(Hearing, hearing_id)
    if not h:
        raise HTTPException(404, "Hearing not found")
    return h


@router.get("", response_model=Page[HearingOut])
def list_hearings(case_id: int | None = None, date_from: date | None = None, date_to: date | None = None,
                  period: Literal["all", "upcoming", "previous"] = "all", status: str = "all",
                  params: PageParams = Depends(), db: Session = Depends(get_db), user: User = Depends(require("hearings.read"))):
    stmt = select(Hearing).options(joinedload(Hearing.case))
    if user.role == "Client":
        if case_id is not None:
            case = db.get(Case, case_id)
            if not case or not user.client_id or case.client_id != user.client_id:
                raise HTTPException(404, "Case not found")
        stmt = stmt.where(Hearing.case.has(Case.client_id == user.client_id)) if user.client_id else stmt.where(false())
    if case_id:
        stmt = stmt.where(Hearing.case_id == case_id)
    if date_from:
        stmt = stmt.where(Hearing.hearing_date >= date_from)
    if date_to:
        stmt = stmt.where(Hearing.hearing_date <= date_to)
    if status != "all":
        stmt = stmt.where(Hearing.status == status)
    today = date.today()
    if period == "upcoming":
        stmt = stmt.where(Hearing.hearing_date >= today).order_by(Hearing.hearing_date, Hearing.id)
    elif period == "previous":
        stmt = stmt.where(Hearing.hearing_date < today).order_by(Hearing.hearing_date.desc(), Hearing.id)
    else:
        stmt = stmt.order_by(Hearing.hearing_date, Hearing.id)
    return paginate(db, stmt, params)


@router.get("/reminders", response_model=list[HearingOut])
def reminders(db: Session = Depends(get_db), user: User = Depends(require("hearings.read"))):
    """Scheduled hearings whose reminder window (hearing date minus reminder_days) has started."""
    today = date.today()
    stmt = select(Hearing).options(joinedload(Hearing.case)).where(
        Hearing.status == "Scheduled", Hearing.hearing_date >= today, Hearing.hearing_date <= today + timedelta(days=30)).order_by(Hearing.hearing_date)
    if user.role == "Client":
        stmt = stmt.where(Hearing.case.has(Case.client_id == user.client_id)) if user.client_id else stmt.where(false())
    rows = db.scalars(stmt).all()
    return [h for h in rows if h.hearing_date - timedelta(days=h.reminder_days) <= today]


@router.post("", response_model=HearingOut, status_code=201)
def create_hearing(data: HearingIn, db: Session = Depends(get_db), user=Depends(require("hearings.write"))):
    case = db.get(Case, data.case_id)
    if not case:
        raise HTTPException(422, "Selected case does not exist")
    hearing = Hearing(**data.model_dump())
    hearing.court = hearing.court or case.court
    db.add(hearing); db.flush()
    if hearing.purpose in STAGES:
        case.stage = hearing.purpose
    svc.sync_next_hearing(db, case)
    svc.log_event(db, case.id, user, "Hearing added", f"{hearing.hearing_date.isoformat()} {hearing.hearing_type} {hearing.purpose}".strip())
    db.commit(); db.refresh(hearing)
    return hearing


@router.patch("/{hearing_id}", response_model=HearingOut)
def update_hearing(hearing_id: int, data: HearingUpdate, db: Session = Depends(get_db), user=Depends(require("hearings.write"))):
    hearing = get_or_404(db, hearing_id)
    for k, v in data.model_dump(exclude_unset=True).items():
        if k in ("hearing_date", "status", "hearing_type") and v is None:
            raise HTTPException(422, f"{k} cannot be empty")
        setattr(hearing, k, v)
    db.flush()
    svc.sync_next_hearing(db, hearing.case)
    svc.log_event(db, hearing.case_id, user, "Hearing updated", f"{hearing.hearing_date.isoformat()}: {hearing.status}")
    db.commit(); db.refresh(hearing)
    return hearing


@router.delete("/{hearing_id}", status_code=204)
def delete_hearing(hearing_id: int, db: Session = Depends(get_db), user=Depends(require("hearings.delete"))):
    hearing = get_or_404(db, hearing_id)
    case = hearing.case
    svc.log_event(db, case.id, user, "Hearing removed", hearing.hearing_date.isoformat())
    db.delete(hearing); db.flush()
    svc.sync_next_hearing(db, case)
    db.commit()
