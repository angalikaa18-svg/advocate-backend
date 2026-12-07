from datetime import datetime, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import has_perm, refresh_role_perms
from app.core.security import decode_token
from app.db.session import get_db
from app.models import RevokedToken, User

bearer = HTTPBearer(auto_error=False)


def _unauthorized(msg="Not authenticated"):
    return HTTPException(status.HTTP_401_UNAUTHORIZED, msg, headers={"WWW-Authenticate": "Bearer"})


def get_token_payload(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    if not creds:
        raise _unauthorized()
    payload = decode_token(creds.credentials)
    if not payload:
        raise _unauthorized("Invalid or expired token")
    return payload


def get_current_user(payload: dict = Depends(get_token_payload), db: Session = Depends(get_db)) -> User:
    if db.get(RevokedToken, payload["jti"]):
        raise _unauthorized("Session ended. Please log in again.")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active or user.status != "active":
        raise _unauthorized("Account is inactive")
    return user


def require(perm: str):
    def checker(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        refresh_role_perms(db)
        if not has_perm(user.role, perm):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to do this")
        return user
    return checker


def require_staff(user: User = Depends(get_current_user)) -> User:
    if user.role == "Client":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Staff access required")
    return user
