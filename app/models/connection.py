from datetime import datetime

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_class import Base


class Connection(Base):
    __tablename__ = "connections"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="Not connected")  # Connected | Not connected | Setup required
    last_sync: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    config_encrypted: Mapped[str] = mapped_column(Text, default="")
