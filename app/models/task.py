from datetime import date

from sqlalchemy import Date, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_class import Base, TimestampMixin


class Task(Base, TimestampMixin):
    __tablename__ = "tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(250))
    description: Mapped[str] = mapped_column(Text, default="")
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id", ondelete="SET NULL"), index=True)
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    priority: Mapped[str] = mapped_column(String(10), default="Medium")
    status: Mapped[str] = mapped_column(String(15), default="Open", index=True)
    due_date: Mapped[date | None] = mapped_column(Date, index=True)
    case_obj = relationship("Case", back_populates="tasks")
    assignee_obj = relationship("User", foreign_keys=[assignee_id])

    @property
    def case_no(self) -> str:
        return self.case_obj.case_no if self.case_obj else ""

    @property
    def assignee(self) -> str:
        return self.assignee_obj.name if self.assignee_obj else ""
