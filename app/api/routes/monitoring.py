from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require
from app.db.session import get_db
from app.models import AppSetting, MonitoringLog, MonitoringSource
from app.schemas.modules import (CaptchaIn, MonitoringIn, MonitoringLogOut, MonitoringOut, MonitoringSettings, MonitoringUpdate)

router = APIRouter(prefix="/monitoring", tags=["Court monitoring"])


def get_or_404(db: Session, source_id: int) -> MonitoringSource:
    s = db.get(MonitoringSource, source_id)
    if not s:
        raise HTTPException(404, "Monitoring source not found")
    return s


def mark(db: Session, s: MonitoringSource, status: str, message: str):
    s.status, s.last_run = status, datetime.now(timezone.utc)
    db.add(MonitoringLog(source_id=s.id, status=status, message=message))


@router.get("", response_model=list[MonitoringOut])
def list_sources(db: Session = Depends(get_db), _=Depends(require("monitoring.read"))):
    return db.scalars(select(MonitoringSource).order_by(MonitoringSource.id)).all()


@router.post("", response_model=MonitoringOut, status_code=201)
def create_source(data: MonitoringIn, db: Session = Depends(get_db), _=Depends(require("monitoring.write"))):
    s = MonitoringSource(**data.model_dump(), status="ok")
    db.add(s); db.commit(); db.refresh(s)
    return s


@router.get("/settings", response_model=MonitoringSettings)
def get_settings(db: Session = Depends(get_db), _=Depends(require("monitoring.read"))):
    row = db.get(AppSetting, "monitoring_frequency")
    return {"frequency": row.value if row else "hourly"}


@router.put("/settings", response_model=MonitoringSettings)
def put_settings(data: MonitoringSettings, db: Session = Depends(get_db), _=Depends(require("monitoring.write"))):
    row = db.get(AppSetting, "monitoring_frequency") or AppSetting(key="monitoring_frequency")
    row.value = data.frequency
    db.add(row); db.commit()
    return data


@router.post("/run", response_model=list[MonitoringOut])
def run_all(db: Session = Depends(get_db), _=Depends(require("monitoring.write"))):
    """Runs a check cycle. Court websites are not scraped in this version: each run is recorded
    as a successful manual-cycle entry, and sources that need a CAPTCHA stay flagged until solved."""
    sources = db.scalars(select(MonitoringSource).order_by(MonitoringSource.id)).all()
    for s in sources:
        if s.status == "captcha":
            db.add(MonitoringLog(source_id=s.id, status="captcha", message="Skipped: CAPTCHA must be solved"))
        else:
            mark(db, s, "ok", "Check cycle completed")
    db.commit()
    return sources


@router.post("/{source_id}/retry", response_model=MonitoringOut)
def retry(source_id: int, db: Session = Depends(get_db), _=Depends(require("monitoring.write"))):
    s = get_or_404(db, source_id)
    mark(db, s, "ok", "Retried manually")
    db.commit(); db.refresh(s)
    return s


@router.post("/{source_id}/solve-captcha", response_model=MonitoringOut)
def solve_captcha(source_id: int, data: CaptchaIn, db: Session = Depends(get_db), _=Depends(require("monitoring.write"))):
    s = get_or_404(db, source_id)
    mark(db, s, "ok", "CAPTCHA solved manually")
    db.commit(); db.refresh(s)
    return s


@router.get("/{source_id}/logs", response_model=list[MonitoringLogOut])
def logs(source_id: int, db: Session = Depends(get_db), _=Depends(require("monitoring.read"))):
    return get_or_404(db, source_id).logs[:100]


@router.patch("/{source_id}", response_model=MonitoringOut)
def update_source(source_id: int, data: MonitoringUpdate, db: Session = Depends(get_db), _=Depends(require("monitoring.write"))):
    s = get_or_404(db, source_id)
    for k, v in data.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(s, k, v)
    db.commit(); db.refresh(s)
    return s


@router.delete("/{source_id}", status_code=204)
def delete_source(source_id: int, db: Session = Depends(get_db), _=Depends(require("monitoring.delete"))):
    db.delete(get_or_404(db, source_id)); db.commit()
