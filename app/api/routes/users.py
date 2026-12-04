import json

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require, require_staff
from app.core.permissions import ALL_PERMS, MATRIX, ROLE_PERMS, ROLES, apply_role_perms, export_role_perms, has_perm
from app.core.security import hash_password
from app.db.session import get_db
from app.models import AppSetting, Client, User
from app.schemas.auth import UserApproveIn, UserCreate, UserOut, UserUpdate
from app.schemas.common import CamelModel

router = APIRouter(tags=["Users and access"])


class UserOption(CamelModel):
    id: int
    name: str


@router.get("/users/options", response_model=list[UserOption])
def user_options(db: Session = Depends(get_db), _: User = Depends(require_staff)):
    return db.scalars(select(User).where(User.is_active.is_(True), User.role != "Client").order_by(User.name)).all()


@router.get("/users", response_model=list[UserOut])
def list_users(q: str = Query(""), db: Session = Depends(get_db), _: User = Depends(require("users.read"))):
    stmt = select(User).order_by(User.id)
    if q:
        stmt = stmt.where(or_(User.name.ilike(f"%{q}%"), User.email.ilike(f"%{q}%")))
    return db.scalars(stmt).all()


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(data: UserCreate, db: Session = Depends(get_db), _: User = Depends(require("users.write"))):
    if db.scalar(select(User.id).where(User.email == data.email.lower())):
        raise HTTPException(409, "A user with this email already exists")
    if data.role == "Client" and (not data.client_id or not db.get(Client, data.client_id)):
        raise HTTPException(422, "Client users must be linked to an existing client")
    user = User(name=data.name, email=data.email.lower(), role=data.role, client_id=data.client_id if data.role == "Client" else None,
                password_hash=hash_password(data.password))
    db.add(user); db.commit(); db.refresh(user)
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: int, data: UserUpdate, db: Session = Depends(get_db), me: User = Depends(require("users.write"))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    values = data.model_dump(exclude_unset=True)
    if user.id == me.id and (values.get("is_active") is False or ("role" in values and values["role"] != "Admin")):
        raise HTTPException(400, "You cannot deactivate or demote your own account")
    if "password" in values:
        user.password_hash = hash_password(values.pop("password"))
    for k, v in values.items():
        setattr(user, k, v)
    if "is_active" in values and user.status in ("active", "inactive"):
        user.status = "active" if user.is_active else "inactive"
    db.commit(); db.refresh(user)
    return user


@router.post("/users/{user_id}/approve", response_model=UserOut)
def approve_user(user_id: int, data: UserApproveIn, db: Session = Depends(get_db), _: User = Depends(require("users.write"))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    if data.role == "Client" and (not data.client_id or not db.get(Client, data.client_id)):
        raise HTTPException(422, "Client users must be linked to an existing client")
    user.role = data.role
    user.client_id = data.client_id if data.role == "Client" else None
    user.is_active = True
    user.status = "active"
    db.commit(); db.refresh(user)
    return user


@router.post("/users/{user_id}/reject", response_model=UserOut)
def reject_user(user_id: int, db: Session = Depends(get_db), me: User = Depends(require("users.write"))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    if user.id == me.id:
        raise HTTPException(400, "You cannot reject your own account")
    user.is_active = False
    user.status = "rejected"
    db.commit(); db.refresh(user)
    return user


@router.delete("/users/{user_id}", status_code=204)
def delete_user(user_id: int, db: Session = Depends(get_db), me: User = Depends(require("users.delete"))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    if user.id == me.id:
        raise HTTPException(400, "You cannot delete your own account")
    db.delete(user); db.commit()


class RolePermIn(CamelModel):
    role: str
    perm: str
    enabled: bool


def _sync_perms(db: Session) -> None:
    row = db.get(AppSetting, "role_permissions")
    if row and row.value:
        try:
            apply_role_perms(json.loads(row.value))
        except json.JSONDecodeError:
            pass


@router.get("/roles/permissions")
def permission_matrix(db: Session = Depends(get_db), _: User = Depends(require_staff)):
    _sync_perms(db)
    return {"roles": ROLES, "rows": [{"name": name, "perm": perm, "roles": {r: has_perm(r, perm) for r in ROLES}} for name, perm in MATRIX]}


@router.put("/roles/permissions")
def update_permission(data: RolePermIn, db: Session = Depends(get_db), _: User = Depends(require("users.write"))):
    _sync_perms(db)
    if data.role not in ROLE_PERMS or data.role == "Admin":
        raise HTTPException(400, "Cannot modify permissions for this role")
    if data.perm not in ALL_PERMS:
        raise HTTPException(422, "Unknown permission")
    if data.enabled:
        ROLE_PERMS[data.role].add(data.perm)
    else:
        ROLE_PERMS[data.role].discard(data.perm)
    setting = db.get(AppSetting, "role_permissions")
    payload = json.dumps(export_role_perms())
    if setting:
        setting.value = payload
    else:
        db.add(AppSetting(key="role_permissions", value=payload))
    db.commit()
    return {"roles": ROLES, "rows": [{"name": name, "perm": perm, "roles": {r: has_perm(r, perm) for r in ROLES}} for name, perm in MATRIX]}
