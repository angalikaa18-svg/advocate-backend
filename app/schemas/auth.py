from datetime import datetime
from typing import Literal

from pydantic import EmailStr, Field

from app.schemas.common import CamelModel

Role = Literal["Admin", "Advocate", "Junior", "Clerk", "Client"]


class LoginIn(CamelModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class RegisterIn(CamelModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=100)


class UserApproveIn(CamelModel):
    role: Role
    client_id: int | None = None


class ChangePasswordIn(CamelModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=100)


class ForgotPasswordIn(CamelModel):
    email: EmailStr


class ResetPasswordIn(CamelModel):
    token: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=100)


class InviteCreateIn(CamelModel):
    email: EmailStr | None = None


class InviteOut(CamelModel):
    token: str
    invite_url: str
    email: str
    expires_at: datetime


class InviteInfoOut(CamelModel):
    client_name: str
    email: str


class AcceptInviteIn(CamelModel):
    token: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=8, max_length=100)


class UserOut(CamelModel):
    id: int
    name: str
    email: str
    role: str
    is_active: bool
    status: str = "active"
    client_id: int | None = None
    last_login: datetime | None = None


class UserCreate(CamelModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    role: Role = "Advocate"
    client_id: int | None = None
    password: str = Field(min_length=8, max_length=100)


class UserUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    role: Role | None = None
    is_active: bool | None = None
    client_id: int | None = None
    password: str | None = Field(default=None, min_length=8, max_length=100)


class SessionOut(CamelModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
    permissions: list[str]


class MeOut(CamelModel):
    user: UserOut
    permissions: list[str]
