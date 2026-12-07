"""Seed sample data:  python -m app.seed   (use --reset to wipe seeded tables first)."""
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.engine import make_url

from app.core.config import settings
from app.core.security import hash_password
from app.core.time import today_ist
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models import (Case, CaseEvent, CaseParty, CauseListEntry, Client, Connection, CourtStat, Hearing, Judge, MonitoringLog,
                        MonitoringSource, Notice, Task, User, WatchItem, WatchUpdate)

COURTS = ["Madras High Court, Principal Seat", "District Munsif Court, Madhavaram, Chennai", "Mahila Court, Egmore, Chennai",
          "I Additional Family Court, Chennai", "City Civil Court, Chennai", "Metropolitan Magistrate Court, Saidapet",
          "Principal District Court, Chengalpattu", "Consumer Disputes Redressal Commission, Chennai"]
FIRST = ["S. Murugan", "R. Lakshmi", "P. Karthik", "M. Revathi", "A. Joseph", "K. Meenakshi", "T. Sundar", "N. Vijaya", "G. Prakash",
         "L. Fathima", "B. Ravi", "C. Anitha", "D. Selvam", "E. Priya", "F. Xavier", "H. Kavitha", "I. Mohan", "J. Sangeetha"]
SECOND = ["Balaji Traders", "V. Chandran", "M/s Kaveri Estates", "R. Padma", "State of Tamil Nadu", "S. Imran", "Chennai Metro Water",
          "K. Devaraj", "U. Banu", "T. Gopal"]
TYPES = ["O.S.", "C.S.", "Crl.O.P.", "W.P.", "M.C.", "C.C.", "C.M.A.", "W.A."]
JUDGES = ["Hon'ble Justice A. Raman", "Smt. V. Anandhi, Judge", "Thiru. M. Chellappa, Munsif", "Tmt. S. Jayanthi, Judge"]
CLIENTS = [("Mrs. Devi John Peter Raj", "Individual", "9840011223"), ("V. Mabubsha", "Individual", "9841122334"),
           ("Praveen Dante Rajagopal", "Individual", "9842233445"), ("K. Rajeshwari", "Individual", "9843344556"),
           ("M/s Kaveri Estates", "Company", "04424334455"), ("Balaji Traders", "Company", "04425445566")]
SPLIT = lambda s: s.split(" v. ")[0].split(" Vs ")[0]


def d(y, m, day):
    return date(y, m, day)


def _backup_before_reset(db_url_str: str, db_name: str) -> None:
    backups_dir = Path("backups")
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_file = backups_dir / f"{db_name}_{stamp}.sql"
    url = make_url(db_url_str)
    pg_url = url.set(drivername="postgresql").render_as_string(hide_password=False)
    subprocess.run(["pg_dump", pg_url, "-f", str(out_file)], check=True)
    print(f"Backup saved to {out_file}")


def run(reset: bool = False, interactive: bool = False):
    if settings.ENVIRONMENT.lower() == "production":
        raise RuntimeError("Refusing to run seed when ENVIRONMENT=production.")

    db_name = make_url(settings.DATABASE_URL).database or ""
    if reset:
        if settings.ENVIRONMENT.lower() != "development" or not (db_name.endswith("_dev") or db_name.endswith("_test")):
            raise RuntimeError(
                f"Refusing --reset: requires ENVIRONMENT=development and database name ending in '_dev' or '_test' (got ENVIRONMENT={settings.ENVIRONMENT!r}, db={db_name!r})."
            )
        if interactive:
            _backup_before_reset(settings.DATABASE_URL, db_name)
            print(f"About to wipe and re-seed database: {db_name}")
            typed = input("Type the database name to confirm: ").strip()
            if typed != db_name:
                raise RuntimeError("Database name did not match. Aborting --reset.")

    db = SessionLocal()
    if reset:
        tables = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables) if t.name != "alembic_version")
        db.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE")); db.commit()
    if db.scalar(select(User.id).limit(1)):
        print("Database already has data. Use --reset to re-seed."); return

    # users
    users = [User(name="A. Nachiappan", email=settings.SEED_ADMIN_EMAIL, role="Admin", password_hash=hash_password(settings.SEED_ADMIN_PASSWORD)),
             User(name="S. Priyadharshini", email="priya@lexandmarx.in", role="Advocate", password_hash=hash_password("Advocate@123")),
             User(name="R. Karthikeyan", email="karthik@lexandmarx.in", role="Junior", password_hash=hash_password("Junior@1234")),
             User(name="M. Selvi", email="selvi@lexandmarx.in", role="Clerk", password_hash=hash_password("Clerk@12345"), is_active=False)]
    db.add_all(users); db.flush()
    admin = users[0]

    clients = [Client(name=n, client_type=t, phone=p, email="", address="Chennai, Tamil Nadu") for n, t, p in CLIENTS]
    clients[0].email = "devi@client.lexandmarx.in"
    clients[2].email = "praveen@client.lexandmarx.in"
    db.add_all(clients); db.flush()
    db.add_all([
        User(name=clients[0].name, email="devi@client.lexandmarx.in", role="Client", client_id=clients[0].id, password_hash=hash_password("Client@1234")),
        User(name=clients[2].name, email="praveen@client.lexandmarx.in", role="Client", client_id=clients[2].id, password_hash=hash_password("Client@1234")),
    ])
    db.flush()

    today = today_ist()
    # cases: the first 4 mirror the original dashboard screenshot
    featured = [
        dict(case_no="DVC.108/2024", parties="Mrs. Devi John Peter RAJ v. Mr. Jhon Peter Raj", ref="LM-024", court=COURTS[2], status="Not verified", client=0),
        dict(case_no="O.S.42/2024", parties="V. Mabubsha v. A. Fhadurnissa", ref="LM-011", role="Respondent", court=COURTS[1], status="Not verified", client=1),
        dict(case_no="Crl.R.C. 2280", parties="ABHINAV DEGA Vs PRAVEEN DANTE RAJAGOPAL", court=COURTS[0], status="Pending", next_hearing=today + timedelta(days=5),
             office_list="Manual entry", office_list_date=None, check_result="unavailable", client=2, judge=JUDGES[0]),
        dict(case_no="H.M.O.P.1080/2022", parties="K. Rajeshwari v. E. Ramesh", ref="LM-006", court=COURTS[3], status="Not verified", client=3, judge=JUDGES[1]),
    ]
    skip = [6, 11, 24]
    refs = [n for n in range(1, 39) if n not in skip]
    past = [today - timedelta(days=60), today - timedelta(days=45), today - timedelta(days=30), today - timedelta(days=15)]
    generated = []
    for i in range(34):
        pending = i % 5 == 2
        generated.append(dict(
            case_no=f"{TYPES[i % 8]}{20 + (i * 37) % 1900}/{2021 + i % 5}", parties=f"{FIRST[i % 18]} v. {SECOND[(i * 3) % 10]}",
            ref=f"LM-{refs[i]:03d}", role=["Petitioner", "Respondent", ""][i % 3], court=COURTS[(i + 1) % 8],
            next_hearing=past[i % 4] if i % 4 == 1 else None, stage="Evidence" if i % 4 == 1 else "",
            status="Pending" if pending else "Not verified", office_list="Manual entry" if pending else "Office list",
            check_result="unavailable" if pending else "verification_needed", judge=JUDGES[i % 4] if i % 3 == 0 else "",
            client=(i % 6) if i % 4 == 0 else None))
    cases = []
    stamp = datetime.now(timezone.utc)
    for i, spec in enumerate(featured + generated):
        client_idx = spec.pop("client", None)
        spec.setdefault("office_list", "Office list")
        spec.setdefault("office_list_date", d(2026, 9, 27) if spec["office_list"] == "Office list" else None)
        case = Case(**spec, check_date=d(2026, 10, 20), updated_at=stamp - timedelta(minutes=i), created_at=stamp - timedelta(minutes=i), client_id=clients[client_idx].id if client_idx is not None else None, advocate_id=admin.id)
        db.add(case); cases.append(case)
    db.flush()
    for c in cases:
        db.add(CaseEvent(case_id=c.id, user_id=admin.id, action="Created", detail=f"Case {c.case_no} added to the register"))
        if c.next_hearing:
            db.add(Hearing(case_id=c.id, hearing_date=c.next_hearing, court=c.court, purpose=c.stage, status="Scheduled"))
    db.add(CaseEvent(case_id=cases[0].id, user_id=admin.id, action="Note", detail="Internal strategy note: confirm jurisdiction before next hearing."))
    for c in cases[:3]:
        a, _, b = c.parties.replace(" Vs ", " v. ").partition(" v. ")
        db.add_all([CaseParty(case_id=c.id, name=a, party_type="Petitioner"), CaseParty(case_id=c.id, name=b, party_type="Respondent")])

    # tasks
    for title, ci, due, pr, st in [("Draft counter affidavit", 3, today + timedelta(days=4), "High", "Open"), ("Collect vakalatnama from client", 1, today + timedelta(days=2), "Medium", "Open"),
                                  ("File memo of appearance", 0, today - timedelta(days=2), "High", "Open"), ("Verify next hearing date on eCourts", 2, today + timedelta(days=1), "Medium", "In progress"),
                                  ("Call client for document list", 5, today + timedelta(days=6), "Low", "Open"), ("Scan certified copy of order", 4, today - timedelta(days=10), "Low", "Done"),
                                  ("Prepare written statement", 7, today + timedelta(days=10), "High", "Open")]:
        db.add(Task(title=title, case_id=cases[ci].id, due_date=due, priority=pr, status=st, assignee_id=users[ci % 3].id, created_by_id=admin.id))

    # notices
    for ci, typ, title, court, dt, read, summ in [
        (2, "Order", "Interim order uploaded", "Madras High Court", today - timedelta(days=4), False, "Interim order uploaded. Review and attach to the case file."),
        (0, "Notice", "Notice of hearing issued", "Mahila Court, Egmore", today - timedelta(days=6), False, "Notice issued. The date is not yet confirmed on the court record."),
        (3, "Office report", "Office objections raised", "I Additional Family Court", today - timedelta(days=10), True, "Registry raised office objections on the petition. Cure within 7 days."),
        (1, "Cause list", "Case listed in advance list", "District Munsif Court, Madhavaram", today - timedelta(days=12), True, "Case appears in the advance cause list. Date to be verified."),
        (6, "Order", "Order on interlocutory application", "City Civil Court", today - timedelta(days=18), True, "Application disposed. Copy of order available."),
        (8, "Notice", "Notice to opposite party served", "Metropolitan Magistrate Court", today - timedelta(days=21), False, "Service report filed. Opposite party to appear on the next date.")]:
        db.add(Notice(case_id=cases[ci].id, notice_type=typ, title=title, court=court, notice_date=dt, is_read=read, summary=summ,
                      deadline=dt + timedelta(days=7) if typ in ("Order", "Office report") else None))

    # connections
    now = datetime.now(timezone.utc)
    for name, desc in [("eCourts services", "CNR and case status lookups from the national portal."),
                       ("Madras High Court website", "Daily cause lists, advance lists and orders."),
                       ("WhatsApp reminders", "Send hearing reminders to clients and juniors."),
                       ("Email notifications", "Daily digest and alert emails."),
                       ("SMS alerts", "Text alerts for date changes."),
                       ("Google Calendar", "Two-way sync of hearing dates."),
                       ("Cloud storage", "Store petitions, orders and annexures.")]:
        db.add(Connection(name=name, description=desc, status="Not connected", last_sync=None))

    # monitoring, watch, intelligence
    for src, scope in [("Madras High Court, Principal Seat", "42 listings"), ("Mahila Court, Egmore", "3 cases"),
                       ("District Munsif Court, Madhavaram", "5 cases"), ("I Additional Family Court, Chennai", "4 cases"),
                       ("City Civil Court, Chennai", "6 cases"), ("Consumer Commission, Chennai", "2 cases")]:
        s = MonitoringSource(source=src, scope=scope, status="not_started", last_run=None); db.add(s); db.flush()
        db.add(MonitoringLog(source_id=s.id, status="not_started", message="Not started"))
    for c in [c for c in cases if "High Court" in c.court][:3]:
        w = WatchItem(case_id=c.id, last_checked=now, last_update="Listed for hearing; awaiting orders."); db.add(w); db.flush()
        db.add(WatchUpdate(watch_id=w.id, text="Listed for hearing; awaiting orders."))
    for n, c, a, ds in [(JUDGES[0], COURTS[0], 3.2, 118), ("Hon'ble Justice K. Subha", COURTS[0], 2.6, 96), (JUDGES[1], COURTS[3], 4.1, 210),
                        (JUDGES[2], COURTS[1], 5.4, 340), (JUDGES[3], COURTS[2], 3.8, 160)]:
        db.add(Judge(name=n, court=c, adjournment=a, disposal=ds))
    for c, v in [("Madras High Court", 118), ("Family Courts", 210), ("Mahila Court", 160), ("District Munsif", 340), ("City Civil Court", 275)]:
        db.add(CourtStat(court=c, avg_days=v))
    today = today_ist()
    for item, cn, pt, bench, pur in [(12, "Crl.R.C. 2280", "Abhinav Dega v. Praveen Dante Rajagopal", "Court Hall 14", "For hearing"),
                                     (27, "W.P. 18452/2026", "K. Devaraj v. State of Tamil Nadu", "Court Hall 7", "For orders"),
                                     (33, "Crl.O.P. 9120/2026", "S. Imran v. State", "Court Hall 14", "Admission"),
                                     (41, "C.M.A. 311/2025", "Balaji Traders v. R. Padma", "Court Hall 3", "For hearing"),
                                     (58, "W.A. 702/2026", "M/s Kaveri Estates v. Chennai Metro Water", "Court Hall 3", "Final hearing")]:
        db.add(CauseListEntry(list_date=today, item=item, case_no=cn, parties=pt, bench=bench, purpose=pur))
    db.commit()
    print(f"Seeded {len(cases)} cases, {len(users)} users. Admin login: {settings.SEED_ADMIN_EMAIL} / {settings.SEED_ADMIN_PASSWORD}")


if __name__ == "__main__":
    run(reset="--reset" in sys.argv, interactive=True)
