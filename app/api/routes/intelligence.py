from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import require
from app.db.session import get_db
from app.models import Case, CauseListEntry, CourtStat, Judge
from app.schemas.modules import (CauseListIn, CauseListOut, CourtStatIn, CourtStatOut, JudgeIn, JudgeOut)

router = APIRouter(prefix="/intelligence", tags=["Court intelligence"])


def one(db: Session, model, obj_id: int, label: str):
    obj = db.get(model, obj_id)
    if not obj:
        raise HTTPException(404, f"{label} not found")
    return obj


def judge_out(db: Session, j: Judge) -> dict:
    cases = db.scalar(select(func.count(Case.id)).where(Case.judge == j.name)) or 0
    return {"id": j.id, "name": j.name, "court": j.court, "adjournment": j.adjournment, "disposal": j.disposal, "cases": cases}


# ---- judges
@router.get("/judges", response_model=list[JudgeOut])
def list_judges(q: str = "", sort: str = "cases", db: Session = Depends(get_db), _=Depends(require("intelligence.read"))):
    stmt = select(Judge)
    if q.strip():
        stmt = stmt.where(or_(Judge.name.ilike(f"%{q.strip()}%"), Judge.court.ilike(f"%{q.strip()}%")))
    rows = [judge_out(db, j) for j in db.scalars(stmt)]
    return sorted(rows, key=lambda r: r.get(sort, 0) if sort in ("cases", "adjournment", "disposal") else 0, reverse=True)


@router.post("/judges", response_model=JudgeOut, status_code=201)
def create_judge(data: JudgeIn, db: Session = Depends(get_db), _=Depends(require("intelligence.write"))):
    if db.scalar(select(Judge.id).where(Judge.name == data.name)):
        raise HTTPException(409, "A judge with this name already exists")
    j = Judge(**data.model_dump()); db.add(j); db.commit(); db.refresh(j)
    return judge_out(db, j)


@router.patch("/judges/{judge_id}", response_model=JudgeOut)
def update_judge(judge_id: int, data: JudgeIn, db: Session = Depends(get_db), _=Depends(require("intelligence.write"))):
    j = one(db, Judge, judge_id, "Judge")
    for k, v in data.model_dump().items():
        setattr(j, k, v)
    db.commit()
    return judge_out(db, j)


@router.delete("/judges/{judge_id}", status_code=204)
def delete_judge(judge_id: int, db: Session = Depends(get_db), _=Depends(require("intelligence.delete"))):
    db.delete(one(db, Judge, judge_id, "Judge")); db.commit()


# ---- court statistics
@router.get("/court-stats", response_model=list[CourtStatOut])
def list_stats(db: Session = Depends(get_db), _=Depends(require("intelligence.read"))):
    return db.scalars(select(CourtStat).order_by(CourtStat.avg_days)).all()


@router.post("/court-stats", response_model=CourtStatOut, status_code=201)
def create_stat(data: CourtStatIn, db: Session = Depends(get_db), _=Depends(require("intelligence.write"))):
    if db.scalar(select(CourtStat.id).where(CourtStat.court == data.court)):
        raise HTTPException(409, "This court already has a statistic")
    s = CourtStat(**data.model_dump()); db.add(s); db.commit(); db.refresh(s)
    return s


@router.patch("/court-stats/{stat_id}", response_model=CourtStatOut)
def update_stat(stat_id: int, data: CourtStatIn, db: Session = Depends(get_db), _=Depends(require("intelligence.write"))):
    s = one(db, CourtStat, stat_id, "Statistic")
    for k, v in data.model_dump().items():
        setattr(s, k, v)
    db.commit(); db.refresh(s)
    return s


@router.delete("/court-stats/{stat_id}", status_code=204)
def delete_stat(stat_id: int, db: Session = Depends(get_db), _=Depends(require("intelligence.delete"))):
    db.delete(one(db, CourtStat, stat_id, "Statistic")); db.commit()


# ---- cause list entries (shown in High Court watch)
@router.get("/cause-list", response_model=list[CauseListOut])
def list_cause(q: str = "", bench: str = "all", list_date: date | None = None, db: Session = Depends(get_db), _=Depends(require("intelligence.read"))):
    stmt = select(CauseListEntry).order_by(CauseListEntry.list_date.desc(), CauseListEntry.item)
    if q.strip():
        stmt = stmt.where(or_(CauseListEntry.case_no.ilike(f"%{q.strip()}%"), CauseListEntry.parties.ilike(f"%{q.strip()}%")))
    if bench != "all":
        stmt = stmt.where(CauseListEntry.bench == bench)
    if list_date:
        stmt = stmt.where(CauseListEntry.list_date == list_date)
    return db.scalars(stmt).all()


@router.post("/cause-list", response_model=CauseListOut, status_code=201)
def create_cause(data: CauseListIn, db: Session = Depends(get_db), _=Depends(require("intelligence.write"))):
    e = CauseListEntry(**data.model_dump()); db.add(e); db.commit(); db.refresh(e)
    return e


@router.delete("/cause-list/{entry_id}", status_code=204)
def delete_cause(entry_id: int, db: Session = Depends(get_db), _=Depends(require("intelligence.delete"))):
    db.delete(one(db, CauseListEntry, entry_id, "Entry")); db.commit()


@router.post("/cause-list/check")
def check_high_court_cause_list(db: Session = Depends(get_db), _=Depends(require("intelligence.write"))):
    from app.connectors.base import ConnectorError
    from app.core.time import today_ist
    from app.models import Case
    from app.worker import get_ecourts_connector

    cases = db.scalars(
        select(Case).where(Case.court.ilike("%Madras High Court%"), Case.cnr != "", Case.status != "Disposed").limit(100)
    ).all()
    if not cases:
        return {"checked": 0, "listed": 0, "status": "No cause-list data", "message": "No Madras High Court cases with CNR."}
    cnr_map = {c.cnr.strip(): c for c in cases}
    try:
        res = get_ecourts_connector(db).check_cause_list(list(cnr_map.keys()))
    except ConnectorError as exc:
        return {"checked": 0, "listed": 0, "status": "Error", "message": str(exc)}

    items = (res.get("data") or {}).get("results") or (res.get("data") if isinstance(res.get("data"), list) else [])
    if not items:
        return {"checked": len(cnr_map), "listed": 0, "status": "No cause-list data", "message": "No cause-list data returned."}

    today = today_ist()
    listed = 0
    for row in items:
        if not row.get("listed", True):
            continue
        cnr = row.get("cnr", "")
        case = cnr_map.get(cnr)
        if not case:
            continue
        listed += 1
        db.add(CauseListEntry(
            list_date=today,
            item=int(row.get("item") or 0),
            case_no=case.case_no,
            parties=case.parties,
            bench=row.get("bench", "High Court"),
            purpose=row.get("purpose", "Listed"),
        ))
    db.commit()
    return {"checked": len(cnr_map), "listed": listed, "status": "Listed" if listed else "Not listed", "message": f"Checked {len(cnr_map)} cases; {listed} listed."}
