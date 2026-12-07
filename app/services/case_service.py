from datetime import date, timedelta

from sqlalchemy import and_, false, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.time import today_ist
from app.models import Case, CaseEvent, Hearing, User

LABELS = {"case_no": "Case number", "parties": "Parties", "court": "Court", "judge": "Judge", "ref": "Office reference", "role": "Our side",
          "cnr": "CNR", "stage": "Stage", "status": "Status", "next_hearing": "Next hearing", "client_id": "Client", "advocate_id": "Advocate",
          "case_type": "Case type"}


def upcoming_cond():
    return and_(Case.status != "Disposed", Case.next_hearing >= today_ist())


def review_cond():
    return and_(Case.status != "Disposed", or_(Case.next_hearing.is_(None), Case.next_hearing < today_ist()))


def due_reminders(db: Session, user: User | None = None) -> list[Hearing]:
    today = today_ist()
    stmt = select(Hearing).options(joinedload(Hearing.case)).where(
        Hearing.status == "Scheduled",
        Hearing.hearing_date >= today,
        Hearing.hearing_date <= today + timedelta(days=30),
    ).order_by(Hearing.hearing_date)
    if user and user.role == "Client":
        stmt = stmt.where(Hearing.case.has(Case.client_id == user.client_id)) if user.client_id else stmt.where(false())
    rows = db.scalars(stmt).all()
    return [h for h in rows if h.hearing_date - timedelta(days=h.reminder_days) <= today]


def log_event(db: Session, case_id: int, user: User | None, action: str, detail: str = "") -> None:
    db.add(CaseEvent(case_id=case_id, user_id=user.id if user else None, action=action, detail=detail))


def sync_next_hearing(db: Session, case: Case) -> None:
    """next_hearing = nearest scheduled date from today, else the latest overdue scheduled date, else empty."""
    dates = list(db.scalars(select(Hearing.hearing_date).where(Hearing.case_id == case.id, Hearing.status == "Scheduled")))
    upcoming = [d for d in dates if d >= today_ist()]
    case.next_hearing = min(upcoming) if upcoming else (max(dates) if dates else None)


def ensure_hearing_for_date(db: Session, case: Case) -> None:
    """When a user types a next hearing date on the case, keep the hearing diary in step."""
    if not case.next_hearing:
        return
    exists = db.scalar(select(Hearing.id).where(Hearing.case_id == case.id, Hearing.hearing_date == case.next_hearing).limit(1))
    if not exists:
        db.add(Hearing(case_id=case.id, hearing_date=case.next_hearing, court=case.court, purpose=case.stage))


def apply_case_update(db: Session, case: Case, data: dict, user: User) -> None:
    changes = []
    for key, value in data.items():
        old = getattr(case, key)
        if old != value:
            changes.append(f"{LABELS.get(key, key)}: {old or '-'} → {value or '-'}")
            setattr(case, key, value)
    if changes:
        if "next_hearing" in data:
            ensure_hearing_for_date(db, case)
        log_event(db, case.id, user, "Updated", "; ".join(changes))
