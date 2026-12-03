from datetime import date

from sqlalchemy import Boolean, Date, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_class import Base, TimestampMixin


class Notice(Base, TimestampMixin):
    __tablename__ = "notices"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(250))
    notice_type: Mapped[str] = mapped_column(String(30), default="Notice")
    court: Mapped[str] = mapped_column(String(200), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    notice_date: Mapped[date] = mapped_column(Date, index=True)
    deadline: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(15), default="Open")
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    case_obj = relationship("Case", back_populates="notices")

    @property
    def case_no(self) -> str:
        return self.case_obj.case_no if self.case_obj else ""
