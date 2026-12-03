from datetime import date

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models import Case, CaseEvent, Hearing, User

LABELS = {"case_no": "Case number", "parties": "Parties", "court": "Court", "judge": "Judge", "ref": "Office reference", "role": "Our side",
          "cnr": "CNR", "stage": "Stage", "status": "Status", "next_hearing": "Next hearing", "client_id": "Client", "advocate_id": "Advocate",
          "case_type": "Case type"}


def upcoming_cond():
    return and_(Case.status != "Disposed", Case.next_hearing >= date.today())


def review_cond():
    return and_(Case.status != "Disposed", or_(Case.next_hearing.is_(None), Case.next_hearing < date.today()))


def log_event(db: Session, case_id: int, user: User | None, action: str, detail: str = "") -> None:
    db.add(CaseEvent(case_id=case_id, user_id=user.id if user else None, action=action, detail=detail))


def sync_next_hearing(db: Session, case: Case) -> None:
    """next_hearing = nearest scheduled date from today, else the latest overdue scheduled date, else empty."""
    dates = list(db.scalars(select(Hearing.hearing_date).where(Hearing.case_id == case.id, Hearing.status == "Scheduled")))
    upcoming = [d for d in dates if d >= date.today()]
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
