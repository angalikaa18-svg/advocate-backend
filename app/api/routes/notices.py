from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import false, or_, select, update
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require
from app.api.pagination import PageParams, paginate
from app.db.session import get_db
from app.models import Case, Notice, User
from app.schemas.common import Page
from app.schemas.modules import NoticeIn, NoticeOut, NoticeUpdate

router = APIRouter(prefix="/notices", tags=["Court notices"])


def get_or_404(db: Session, notice_id: int) -> Notice:
    n = db.get(Notice, notice_id)
    if not n:
        raise HTTPException(404, "Notice not found")
    return n


@router.get("", response_model=Page[NoticeOut])
def list_notices(q: str = "", show: str = "all", case_id: int | None = None, params: PageParams = Depends(),
                 db: Session = Depends(get_db), user: User = Depends(require("notices.read"))):
    stmt = select(Notice).options(joinedload(Notice.case_obj)).order_by(Notice.notice_date.desc(), Notice.id.desc())
    if user.role == "Client":
        if case_id is not None:
            case = db.get(Case, case_id)
            if not case or not user.client_id or case.client_id != user.client_id:
                raise HTTPException(404, "Case not found")
        stmt = stmt.where(Notice.case_obj.has(Case.client_id == user.client_id)) if user.client_id else stmt.where(false())
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Notice.title.ilike(like), Notice.court.ilike(like)))
    if show == "unread":
        stmt = stmt.where(Notice.is_read.is_(False))
    elif show in ("Order", "Notice", "Office report", "Cause list"):
        stmt = stmt.where(Notice.notice_type == show)
    if case_id:
        stmt = stmt.where(Notice.case_id == case_id)
    return paginate(db, stmt, params)


@router.post("", response_model=NoticeOut, status_code=201)
def create_notice(data: NoticeIn, db: Session = Depends(get_db), _=Depends(require("notices.write"))):
    if data.case_id and not db.get(Case, data.case_id):
        raise HTTPException(422, "Selected case does not exist")
    notice = Notice(**data.model_dump())
    db.add(notice); db.commit(); db.refresh(notice)
    return notice


@router.post("/mark-all-read", status_code=204)
def mark_all_read(db: Session = Depends(get_db), _=Depends(require("notices.write"))):
    db.execute(update(Notice).values(is_read=True)); db.commit()


@router.patch("/{notice_id}", response_model=NoticeOut)
def update_notice(notice_id: int, data: NoticeUpdate, db: Session = Depends(get_db), _=Depends(require("notices.write"))):
    notice = get_or_404(db, notice_id)
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(notice, k, v)
    db.commit(); db.refresh(notice)
    return notice


@router.delete("/{notice_id}", status_code=204)
def delete_notice(notice_id: int, db: Session = Depends(get_db), _=Depends(require("notices.delete"))):
    db.delete(get_or_404(db, notice_id)); db.commit()
