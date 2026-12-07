import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import require, require_staff
from app.api.pagination import PageParams, paginate
from app.core.config import settings
from app.db.session import get_db
from app.models import Client, ClientInvite, User
from app.schemas.auth import InviteCreateIn, InviteOut
from app.schemas.common import Page
from app.schemas.modules import ClientIn, ClientOut, ClientUpdate
from app.services.notify import send_email

router = APIRouter(prefix="/clients", tags=["Clients"])


def get_or_404(db: Session, client_id: int) -> Client:
    client = db.get(Client, client_id)
    if not client:
        raise HTTPException(404, "Client not found")
    return client


@router.get("", response_model=Page[ClientOut])
def list_clients(q: str = "", params: PageParams = Depends(), db: Session = Depends(get_db), _=Depends(require("clients.read"))):
    stmt = select(Client).options(selectinload(Client.cases)).order_by(Client.name)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Client.name.ilike(like), Client.phone.ilike(like), Client.email.ilike(like)))
    return paginate(db, stmt, params)


@router.get("/options")
def client_options(db: Session = Depends(get_db), _=Depends(require("clients.read"))):
    return [{"id": c.id, "name": c.name} for c in db.scalars(select(Client).order_by(Client.name))]


@router.post("", response_model=ClientOut, status_code=201)
def create_client(data: ClientIn, db: Session = Depends(get_db), _=Depends(require("clients.write"))):
    client = Client(**data.model_dump())
    db.add(client); db.commit(); db.refresh(client)
    return client


@router.get("/{client_id}", response_model=ClientOut)
def get_client(client_id: int, db: Session = Depends(get_db), _=Depends(require("clients.read"))):
    return get_or_404(db, client_id)


@router.patch("/{client_id}", response_model=ClientOut)
def update_client(client_id: int, data: ClientUpdate, db: Session = Depends(get_db), _=Depends(require("clients.write"))):
    client = get_or_404(db, client_id)
    for k, v in data.model_dump(exclude_unset=True).items():
        if k == "name" and not v:
            raise HTTPException(422, "name cannot be empty")
        setattr(client, k, v if v is not None else "")
    db.commit(); db.refresh(client)
    return client


@router.delete("/{client_id}", status_code=204)
def delete_client(client_id: int, db: Session = Depends(get_db), _=Depends(require("clients.delete"))):
    db.delete(get_or_404(db, client_id)); db.commit()


@router.post("/{client_id}/invite", status_code=201)
def invite_client(client_id: int, data: InviteCreateIn | None = None, db: Session = Depends(get_db),
                  staff: User = Depends(require_staff), _=Depends(require("clients.write"))):
    client = get_or_404(db, client_id)
    email = ((data.email if data else None) or client.email or "").strip().lower()
    if not email:
        raise HTTPException(422, "Client email is required to send a portal invite")
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "A user with this email already exists")
    if db.scalar(select(User.id).where(User.client_id == client.id, User.role == "Client")):
        raise HTTPException(409, "This client already has a portal account")
    if not client.email:
        client.email = email

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    expires_at = datetime.now(timezone.utc) + timedelta(days=settings.INVITE_EXPIRE_DAYS)
    invite = ClientInvite(
        client_id=client.id,
        email=email,
        token_hash=token_hash,
        expires_at=expires_at,
        created_by_id=staff.id,
    )
    db.add(invite)
    db.commit()
    invite_url = f"{settings.FRONTEND_URL.rstrip('/')}/portal/invite/{raw_token}"
    send_email(db, email, "Your Lex & Marx Client Portal invite", f"Open this link to set your password and sign in:\n{invite_url}")
    return {"message": "Portal invite created. If email is configured, the invite link has been sent.", "email": email}
