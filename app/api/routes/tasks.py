from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require
from app.api.pagination import PageParams, paginate
from app.db.session import get_db
from app.models import Case, Task, User
from app.schemas.common import Page
from app.schemas.modules import TaskIn, TaskOut, TaskUpdate

router = APIRouter(prefix="/tasks", tags=["Tasks"])


def get_or_404(db: Session, task_id: int) -> Task:
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    return task


def check_links(db: Session, case_id, assignee_id):
    if case_id and not db.get(Case, case_id):
        raise HTTPException(422, "Selected case does not exist")
    if assignee_id and not db.get(User, assignee_id):
        raise HTTPException(422, "Selected user does not exist")


@router.get("", response_model=Page[TaskOut])
def list_tasks(q: str = "", show: Literal["open", "done", "all"] = "open", case_id: int | None = None, assignee_id: int | None = None,
               params: PageParams = Depends(), db: Session = Depends(get_db), _=Depends(require("tasks.read"))):
    stmt = select(Task).options(joinedload(Task.case_obj), joinedload(Task.assignee_obj)).order_by(Task.due_date.asc().nulls_last(), Task.id)
    if q.strip():
        stmt = stmt.where(Task.title.ilike(f"%{q.strip()}%"))
    if show == "open":
        stmt = stmt.where(Task.status != "Done")
    elif show == "done":
        stmt = stmt.where(Task.status == "Done")
    if case_id:
        stmt = stmt.where(Task.case_id == case_id)
    if assignee_id:
        stmt = stmt.where(Task.assignee_id == assignee_id)
    return paginate(db, stmt, params)


@router.post("", response_model=TaskOut, status_code=201)
def create_task(data: TaskIn, db: Session = Depends(get_db), user=Depends(require("tasks.write"))):
    check_links(db, data.case_id, data.assignee_id)
    task = Task(**data.model_dump(), created_by_id=user.id)
    task.assignee_id = task.assignee_id or user.id
    db.add(task); db.commit(); db.refresh(task)
    return task


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(task_id: int, data: TaskUpdate, db: Session = Depends(get_db), _=Depends(require("tasks.write"))):
    task = get_or_404(db, task_id)
    values = data.model_dump(exclude_unset=True)
    check_links(db, values.get("case_id"), values.get("assignee_id"))
    for k, v in values.items():
        if k in ("title", "priority", "status") and v is None:
            raise HTTPException(422, f"{k} cannot be empty")
        setattr(task, k, v)
    db.commit(); db.refresh(task)
    return task


@router.delete("/{task_id}", status_code=204)
def delete_task(task_id: int, db: Session = Depends(get_db), _=Depends(require("tasks.delete"))):
    db.delete(get_or_404(db, task_id)); db.commit()
