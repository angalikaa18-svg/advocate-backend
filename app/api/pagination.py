from fastapi import Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session


class PageParams:
    def __init__(self, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=1000)):
        self.page, self.page_size = page, page_size


def paginate(db: Session, stmt, params: PageParams) -> dict:
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    items = db.scalars(stmt.limit(params.page_size).offset((params.page - 1) * params.page_size)).all()
    return {"items": items, "total": total, "page": params.page, "page_size": params.page_size}
