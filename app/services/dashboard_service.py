from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Case, Connection, Hearing, Notice, Task
from app.services.case_service import review_cond, upcoming_cond


def build_dashboard(db: Session) -> dict:
    count = lambda *where: db.scalar(select(func.count(Case.id)).where(*where)) or 0
    today = date.today()
    upcoming_rows = db.scalars(select(Case).where(upcoming_cond()).order_by(Case.next_hearing, Case.id).limit(3)).all()
    recent = db.scalars(select(Case).order_by(Case.updated_at.desc(), Case.id.desc()).limit(4)).all()
    reminders = db.scalar(select(func.count(Hearing.id)).where(
        Hearing.status == "Scheduled", Hearing.hearing_date >= today, Hearing.hearing_date <= today + timedelta(days=1))) or 0
    ecourts = db.scalar(select(Connection.status).where(Connection.name == "eCourts services"))
    return {
        "office_cases": count(),
        "active_matters": count(Case.status != "Disposed"),
        "upcoming_hearings": count(upcoming_cond()),
        "need_date_review": count(review_cond()),
        "open_tasks": db.scalar(select(func.count(Task.id)).where(Task.status != "Done")) or 0,
        "unread_notices": db.scalar(select(func.count(Notice.id)).where(Notice.is_read.is_(False))) or 0,
        "hearing_reminders": reminders,
        "court_connections": ecourts or "Setup required",
        "upcoming": [{"id": c.id, "caseNo": c.case_no, "nextHearing": c.next_hearing.isoformat()} for c in upcoming_rows],
        "recent_case_ids": [c.id for c in recent],
    }
