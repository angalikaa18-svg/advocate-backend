"""Create the initial Admin user from SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD.

Safe to run in production: does nothing if any user already exists and creates no demo data.
"""
from sqlalchemy import select

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import User


def run() -> bool:
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)):
            print("Users already exist. Skipping admin creation.")
            return False
        user = User(
            name="Admin",
            email=settings.SEED_ADMIN_EMAIL.lower(),
            role="Admin",
            is_active=True,
            status="active",
            password_hash=hash_password(settings.SEED_ADMIN_PASSWORD),
        )
        db.add(user)
        db.commit()
        print(f"Created Admin user: {user.email}")
        return True


if __name__ == "__main__":
    run()
