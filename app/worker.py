"""Background worker for automatic eCourts updates.

Run as a separate process:
  python -m app.worker
"""
import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.connectors.base import ConnectorError, CourtConnector
from app.connectors.ecourts_vendor import ECourtsVendorConnector
from app.core.config import settings
from app.core.security import decrypt_secret
from app.core.time import now_ist, today_ist
from app.db.session import SessionLocal
from app.models import AppSetting, Case, Connection, Hearing, MonitoringLog, MonitoringSource, Notice, User
from app.services import case_service as svc

logger = logging.getLogger("lexmarx.worker")


def get_ecourts_connector(db: Session) -> ECourtsVendorConnector:
    conn = db.scalar(select(Connection).where(Connection.name == "eCourts services"))
    if not conn or not conn.config_encrypted:
        raise ConnectorError("error", "eCourts services connection is not configured.")
    raw = decrypt_secret(conn.config_encrypted)
    cfg = json.loads(raw) if raw else {}
    return ECourtsVendorConnector(cfg.get("apiUrl", ""), cfg.get("apiKey", ""))


def _daily_key() -> str:
    return f"ecourts_daily_calls_{today_ist().isoformat()}"


def _get_int_setting(db: Session, key: str) -> int:
    row = db.get(AppSetting, key)
    try:
        return int(row.value) if row else 0
    except ValueError:
        return 0


def _inc_int_setting(db: Session, key: str) -> int:
    val = _get_int_setting(db, key) + 1
    row = db.get(AppSetting, key)
    if row:
        row.value = str(val)
    else:
        db.add(AppSetting(key=key, value=str(val)))
    return val


def _recently_checked(db: Session, case_id: int) -> bool:
    row = db.get(AppSetting, f"ecourts_case_checked_{case_id}")
    if not row or not row.value:
        return False
    try:
        last = datetime.fromisoformat(row.value)
        return (now_ist() - last) < timedelta(minutes=settings.ECOURTS_MIN_INTERVAL_MINUTES)
    except ValueError:
        return False


def _mark_case_checked(db: Session, case_id: int) -> None:
    key = f"ecourts_case_checked_{case_id}"
    val = now_ist().isoformat()
    row = db.get(AppSetting, key)
    if row:
        row.value = val
    else:
        db.add(AppSetting(key=key, value=val))


def _update_conn_and_monitoring(db: Session, ok: bool, kind: str = "ok", message: str = "") -> None:
    now = datetime.now(timezone.utc)
    conn = db.scalar(select(Connection).where(Connection.name == "eCourts services"))
    if conn:
        if ok:
            conn.status = "Connected"
            conn.last_sync = now
            conn.last_success_at = now
            conn.last_error = ""
        else:
            conn.status = "Error" if kind != "captcha" else conn.status
            conn.last_error = message

    src = db.scalar(select(MonitoringSource).order_by(MonitoringSource.id).limit(1))
    if src:
        src_status = "ok" if ok else ("captcha" if kind == "captcha" else "failed")
        src.status = src_status
        src.last_run = now
        db.add(MonitoringLog(source_id=src.id, status=src_status, message=message or "eCourts sync succeeded"))


def refresh_case_from_court(
    db: Session,
    case: Case,
    connector: CourtConnector | None = None,
    user: User | None = None,
    enforce_interval: bool = False,
) -> tuple[bool, str]:
    if not case.cnr.strip():
        return False, "Case has no CNR."
    if enforce_interval and _recently_checked(db, case.id):
        return False, "Skipped: checked recently."
    if _get_int_setting(db, _daily_key()) >= settings.ECOURTS_MAX_CALLS_PER_DAY:
        logger.warning("eCourts daily call budget (%s) reached.", settings.ECOURTS_MAX_CALLS_PER_DAY)
        return False, "Daily eCourts call budget reached."

    conn_impl = connector or get_ecourts_connector(db)
    _inc_int_setting(db, _daily_key())
    _mark_case_checked(db, case.id)

    try:
        data = conn_impl.fetch_case(case.cnr.strip())
    except ConnectorError as exc:
        case.check_date = today_ist()
        case.check_result = exc.kind
        _update_conn_and_monitoring(db, ok=False, kind=exc.kind, message=str(exc))
        db.commit()
        return False, str(exc)

    changed = False
    if data.get("status") and data["status"] != case.status:
        case.status = data["status"]
        changed = True
    if data.get("stage") and data["stage"] != case.stage:
        case.stage = data["stage"]
        changed = True

    for h in data.get("hearings", []):
        existing = db.scalar(select(Hearing).where(Hearing.case_id == case.id, Hearing.hearing_date == h["hearing_date"]))
        if existing:
            if h.get("purpose") and existing.purpose != h["purpose"]:
                existing.purpose = h["purpose"]; changed = True
            if h.get("outcome") and existing.outcome != h["outcome"]:
                existing.outcome = h["outcome"]; changed = True
            if h.get("status") and existing.status != h["status"]:
                existing.status = h["status"]; changed = True
        else:
            db.add(Hearing(
                case_id=case.id,
                hearing_date=h["hearing_date"],
                court=case.court,
                purpose=h.get("purpose", ""),
                outcome=h.get("outcome", ""),
                status=h.get("status", "Scheduled"),
            ))
            changed = True

    for o in data.get("orders", []):
        exists = db.scalar(select(Notice.id).where(
            Notice.case_id == case.id, Notice.title == o["title"], Notice.notice_date == o["notice_date"]
        ))
        if not exists:
            db.add(Notice(
                case_id=case.id,
                title=o["title"],
                notice_type=o.get("notice_type", "Order"),
                court=case.court,
                summary=o.get("summary", ""),
                notice_date=o["notice_date"],
            ))
            changed = True

    db.flush()
    svc.sync_next_hearing(db, case)
    case.check_date = today_ist()
    case.check_result = "ok"
    if changed:
        svc.log_event(db, case.id, user, "Court sync", "Updated from eCourts")
    _update_conn_and_monitoring(db, ok=True, message=f"Synced {case.case_no}")
    db.commit()
    return True, "Updated from eCourts." if changed else "Checked; no new changes."


def run_court_sync(db: Session, connector: CourtConnector | None = None) -> dict:
    cases = db.scalars(
        select(Case).where(Case.cnr != "", Case.status != "Disposed").order_by(Case.id)
    ).all()
    calls = 0
    updated = 0
    for case in cases:
        if calls >= settings.ECOURTS_MAX_CALLS_PER_RUN:
            logger.info("Reached ECOURTS_MAX_CALLS_PER_RUN (%s).", settings.ECOURTS_MAX_CALLS_PER_RUN)
            break
        if _get_int_setting(db, _daily_key()) >= settings.ECOURTS_MAX_CALLS_PER_DAY:
            logger.warning("Reached ECOURTS_MAX_CALLS_PER_DAY (%s).", settings.ECOURTS_MAX_CALLS_PER_DAY)
            break
        if _recently_checked(db, case.id):
            continue
        ok, _ = refresh_case_from_court(db, case, connector=connector, enforce_interval=True)
        calls += 1
        if ok:
            updated += 1
    return {"calls": calls, "updated": updated}


def run_daily_reminders(db: Session) -> dict:
    from app.services.notify import send_email, send_sms, send_whatsapp_template

    today = today_ist()
    due = svc.due_reminders(db)
    sent = 0
    for h in due:
        case = h.case
        if not case or case.status == "Disposed":
            continue
        date_str = today.isoformat()
        subj = f"Hearing reminder: {case.case_no} on {h.hearing_date.isoformat()}"
        body = f"Case {case.case_no} ({case.parties}) has a scheduled hearing on {h.hearing_date.isoformat()} at {h.court or case.court}."

        # Email to advocate / client
        for email in {x for x in [case.advocate_obj.email if case.advocate_obj else "", case.client_obj.email if case.client_obj else ""] if x}:
            dedupe_key = f"reminder_sent_{h.id}_email_{date_str}_{email}"
            if not db.get(AppSetting, dedupe_key):
                if send_email(db, email, subj, body):
                    db.add(AppSetting(key=dedupe_key, value="1")); db.commit()
                    sent += 1

        # WhatsApp & SMS to client phone
        phone = case.client_obj.phone if case.client_obj else ""
        if phone:
            wa_key = f"reminder_sent_{h.id}_whatsapp_{date_str}"
            if not db.get(AppSetting, wa_key):
                if send_whatsapp_template(db, phone, "hearing_reminder", [case.case_no, h.hearing_date.isoformat()]):
                    db.add(AppSetting(key=wa_key, value="1")); db.commit()
                    sent += 1
            sms_key = f"reminder_sent_{h.id}_sms_{date_str}"
            if not db.get(AppSetting, sms_key):
                if send_sms(db, phone, body):
                    db.add(AppSetting(key=sms_key, value="1")); db.commit()
                    sent += 1
    return {"due": len(due), "sent": sent}


def main() -> None:
    from apscheduler.schedulers.blocking import BlockingScheduler
    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.triggers.interval import IntervalTrigger

    def job():
        with SessionLocal() as db:
            run_court_sync(db)

    def reminder_job():
        with SessionLocal() as db:
            run_daily_reminders(db)

    scheduler = BlockingScheduler()
    scheduler.add_job(job, IntervalTrigger(minutes=30), next_run_time=datetime.now(timezone.utc))
    scheduler.add_job(reminder_job, CronTrigger(hour=8, minute=0))
    logger.info("Starting eCourts & reminder worker...")
    scheduler.start()


if __name__ == "__main__":
    main()
