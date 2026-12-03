from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_class import Base


class WatchItem(Base):
    __tablename__ = "watch_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), unique=True)
    status: Mapped[str] = mapped_column(String(15), default="Watching")
    last_checked: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_update: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    case = relationship("Case")
    updates = relationship("WatchUpdate", cascade="all, delete-orphan", order_by="WatchUpdate.id.desc()")

    @property
    def case_no(self) -> str:
        return self.case.case_no

    @property
    def parties(self) -> str:
        return self.case.parties

    @property
    def court(self) -> str:
        return self.case.court


class WatchUpdate(Base):
    __tablename__ = "watch_updates"
    id: Mapped[int] = mapped_column(primary_key=True)
    watch_id: Mapped[int] = mapped_column(ForeignKey("watch_items.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
