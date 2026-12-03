"""Imports every model so Alembic and Base.metadata see all tables."""
from app.db.base_class import Base  # noqa: F401
from app.models import *  # noqa: F401,F403
