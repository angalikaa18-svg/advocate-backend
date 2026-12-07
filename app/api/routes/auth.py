import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_token_payload
from app.core.config import settings
from app.core.permissions import ROLE_PERMS
from app.core.rate_limit import login_limiter
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import get_db
from app.models import Client, ClientInvite, PasswordResetToken, RevokedToken, User
from app.schemas.auth import AcceptInviteIn, ChangePasswordIn, ForgotPasswordIn, InviteInfoOut, LoginIn, MeOut, RegisterIn, ResetPasswordIn, SessionOut, UserOut
from app.services.notify import send_email

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _valid_invite(db: Session, token: str) -> ClientInvite:
    invite = db.scalar(select(ClientInvite).where(ClientInvite.token_hash == _hash_token(token)))
    now = datetime.now(timezone.utc)
    if not invite or invite.used_at is not None or invite.expires_at <= now:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invite link is invalid or has expired")
    return invite


@router.post("/login", response_model=SessionOut)
def login(data: LoginIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    email = data.email.lower()
    acct_key = f"acct:{ip}:{email}"
    ip_key = f"ip:{ip}"
    retry = max(
        login_limiter.is_limited(acct_key, settings.LOGIN_RATE_LIMIT, settings.LOGIN_RATE_WINDOW_SECONDS),
        login_limiter.is_limited(ip_key, settings.LOGIN_RATE_LIMIT * 4, settings.LOGIN_RATE_WINDOW_SECONDS),
    )
    if retry:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many login attempts. Please try again later.",
            headers={"Retry-After": str(retry)},
        )

    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(data.password, user.password_hash):
        login_limiter.record_failure(acct_key, settings.LOGIN_RATE_WINDOW_SECONDS)
        login_limiter.record_failure(ip_key, settings.LOGIN_RATE_WINDOW_SECONDS)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    if user.status == "pending":
        login_limiter.record_failure(acct_key, settings.LOGIN_RATE_WINDOW_SECONDS)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account is pending admin approval")
    if user.status == "rejected":
        login_limiter.record_failure(acct_key, settings.LOGIN_RATE_WINDOW_SECONDS)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account request was rejected")
    if not user.is_active:
        login_limiter.record_failure(acct_key, settings.LOGIN_RATE_WINDOW_SECONDS)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been deactivated")

    login_limiter.reset(acct_key)
    user.last_login = datetime.now(timezone.utc)
    db.commit()
    token, _, _ = create_access_token(user.id, user.role)
    return {"access_token": token, "user": user, "permissions": sorted(ROLE_PERMS[user.role])}


@router.post("/logout", status_code=204)
def logout(payload: dict = Depends(get_token_payload), db: Session = Depends(get_db)):
    if not db.get(RevokedToken, payload["jti"]):
        db.add(RevokedToken(jti=payload["jti"], expires_at=datetime.fromtimestamp(payload["exp"], tz=timezone.utc)))
        db.commit()
    return Response(status_code=204)


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(get_current_user)):
    return {"user": user, "permissions": sorted(ROLE_PERMS[user.role])}


@router.post("/register", response_model=UserOut, status_code=201)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    email = data.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A user with this email already exists")
    user = User(
        name=data.name.strip(),
        email=email,
        role="Clerk",
        is_active=False,
        status="pending",
        password_hash=hash_password(data.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/change-password", status_code=204)
def change_password(data: ChangePasswordIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    user.password_hash = hash_password(data.new_password)
    db.commit()
    return Response(status_code=204)


@router.post("/forgot-password")
def forgot_password(data: ForgotPasswordIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    if user and user.is_active and user.status == "active":
        raw = secrets.token_urlsafe(32)
        db.add(PasswordResetToken(
            user_id=user.id,
            token_hash=_hash_token(raw),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        ))
        db.commit()
        reset_url = f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token={raw}"
        send_email(db, user.email, "Reset your Lex & Marx password", f"Open this link to reset your password:\n{reset_url}")
    return {"message": "If an active account exists for that email, a password reset link has been sent."}


@router.post("/reset-password", status_code=204)
def reset_password(data: ResetPasswordIn, db: Session = Depends(get_db)):
    rec = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == _hash_token(data.token)))
    now = datetime.now(timezone.utc)
    if not rec or rec.used_at is not None or rec.expires_at <= now:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reset link is invalid or has expired")
    user = db.get(User, rec.user_id)
    if not user or not user.is_active or user.status != "active":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reset link is invalid or has expired")
    user.password_hash = hash_password(data.new_password)
    rec.used_at = now
    db.commit()
    return Response(status_code=204)


@router.get("/invite/{token}", response_model=InviteInfoOut)
def get_invite_info(token: str, db: Session = Depends(get_db)):
    invite = _valid_invite(db, token)
    client = db.get(Client, invite.client_id)
    if not client:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invite link is invalid or has expired")
    return {"client_name": client.name, "email": invite.email}


@router.post("/accept-invite", response_model=SessionOut, status_code=201)
def accept_invite(data: AcceptInviteIn, db: Session = Depends(get_db)):
    invite = _valid_invite(db, data.token)
    client = db.get(Client, invite.client_id)
    if not client:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invite link is invalid or has expired")
    email = invite.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A user with this email already exists")
    if db.scalar(select(User.id).where(User.client_id == client.id, User.role == "Client")):
        raise HTTPException(status.HTTP_409_CONFLICT, "This client already has a portal account")

    now = datetime.now(timezone.utc)
    user = User(
        name=client.name[:120],
        email=email,
        role="Client",
        client_id=client.id,
        password_hash=hash_password(data.password),
        is_active=True,
        last_login=now,
    )
    invite.used_at = now
    db.add(user)
    db.commit()
    db.refresh(user)
    token, _, _ = create_access_token(user.id, user.role)
    return {"access_token": token, "user": user, "permissions": sorted(ROLE_PERMS[user.role])}
