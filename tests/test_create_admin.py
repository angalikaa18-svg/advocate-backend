from sqlalchemy import delete, func, select

from app import create_admin
from app.core.config import settings
from app.db.session import SessionLocal
from app.models import Case, User


def test_create_admin_in_production_and_idempotent(database, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "SEED_ADMIN_EMAIL", "prod.admin@lexandmarx.in")
    monkeypatch.setattr(settings, "SEED_ADMIN_PASSWORD", "ProdAdmin@123")

    # Does nothing when users already exist
    assert create_admin.run() is False

    # When no users exist, creates exactly one Admin user and no demo data
    with SessionLocal() as db:
        db.execute(delete(User))
        db.commit()
        before_cases = db.scalar(select(func.count(Case.id)))

    assert create_admin.run() is True
    assert create_admin.run() is False

    with SessionLocal() as db:
        users = db.scalars(select(User)).all()
        assert len(users) == 1
        assert users[0].email == "prod.admin@lexandmarx.in"
        assert users[0].role == "Admin"
        assert users[0].is_active is True
        assert db.scalar(select(func.count(Case.id))) == before_cases

    from app import seed
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    seed.run(reset=True)
