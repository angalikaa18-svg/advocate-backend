from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require
from app.db.session import get_db
from app.models import Case, WatchItem, WatchUpdate
from app.schemas.modules import WatchIn, WatchNoteIn, WatchNoteOut, WatchOut, WatchUpdateIn

router = APIRouter(prefix="/watch", tags=["High Court watch"])


def get_or_404(db: Session, watch_id: int) -> WatchItem:
    item = db.get(WatchItem, watch_id)
    if not item:
        raise HTTPException(404, "Watch item not found")
    return item


@router.get("", response_model=list[WatchOut])
def list_watch(db: Session = Depends(get_db), _=Depends(require("watch.read"))):
    return db.scalars(select(WatchItem).options(joinedload(WatchItem.case)).order_by(WatchItem.id)).all()


@router.post("", response_model=WatchOut, status_code=201)
def add_watch(data: WatchIn, db: Session = Depends(get_db), _=Depends(require("watch.write"))):
    if not db.get(Case, data.case_id):
        raise HTTPException(422, "Selected case does not exist")
    if db.scalar(select(WatchItem.id).where(WatchItem.case_id == data.case_id)):
        raise HTTPException(409, "This case is already being watched")
    item = WatchItem(case_id=data.case_id)
    db.add(item); db.commit(); db.refresh(item)
    return item


@router.patch("/{watch_id}", response_model=WatchOut)
def set_status(watch_id: int, data: WatchUpdateIn, db: Session = Depends(get_db), _=Depends(require("watch.write"))):
    item = get_or_404(db, watch_id)
    item.status = data.status
    db.commit(); db.refresh(item)
    return item


@router.delete("/{watch_id}", status_code=204)
def remove_watch(watch_id: int, db: Session = Depends(get_db), _=Depends(require("watch.write"))):
    db.delete(get_or_404(db, watch_id)); db.commit()


@router.get("/{watch_id}/updates", response_model=list[WatchNoteOut])
def list_updates(watch_id: int, db: Session = Depends(get_db), _=Depends(require("watch.read"))):
    return get_or_404(db, watch_id).updates


@router.post("/{watch_id}/updates", response_model=WatchNoteOut, status_code=201)
def add_update(watch_id: int, data: WatchNoteIn, db: Session = Depends(get_db), _=Depends(require("watch.write"))):
    item = get_or_404(db, watch_id)
    note = WatchUpdate(watch_id=item.id, text=data.text)
    item.last_update = data.text
    item.last_checked = datetime.now(timezone.utc)
    db.add(note); db.commit(); db.refresh(note)
    return note
