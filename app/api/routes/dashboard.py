from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require, require_staff
from app.db.session import get_db
from app.schemas.modules import DashboardOut
from app.services.dashboard_service import build_dashboard

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("", response_model=DashboardOut)
def dashboard(db: Session = Depends(get_db), _=Depends(require_staff), __=Depends(require("cases.read"))):
    return build_dashboard(db)
