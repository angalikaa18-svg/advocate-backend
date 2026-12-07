from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_class import Base, TimestampMixin


class Case(Base, TimestampMixin):
    __tablename__ = "cases"
    __table_args__ = (UniqueConstraint("court", "case_no", name="uq_cases_court_case_no"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    case_no: Mapped[str] = mapped_column(String(80), index=True)
    case_type: Mapped[str] = mapped_column(String(30), default="")
    parties: Mapped[str] = mapped_column(String(400))
    court: Mapped[str] = mapped_column(String(200), index=True)
    judge: Mapped[str] = mapped_column(String(160), default="")
    ref: Mapped[str] = mapped_column(String(40), default="", index=True)
    role: Mapped[str] = mapped_column(String(20), default="")  # our side
    cnr: Mapped[str] = mapped_column(String(40), default="", index=True)
    stage: Mapped[str] = mapped_column(String(60), default="")
    status: Mapped[str] = mapped_column(String(20), default="Pending", index=True)
    next_hearing: Mapped[date | None] = mapped_column(Date, index=True)
    source: Mapped[str] = mapped_column(String(60), default="Lex & Marx")
    office_list: Mapped[str] = mapped_column(String(40), default="Manual entry")
    office_list_date: Mapped[date | None] = mapped_column(Date)
    check_date: Mapped[date | None] = mapped_column(Date)
    check_result: Mapped[str] = mapped_column(String(40), default="verification_needed")
    advocate_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    client_id: Mapped[int | None] = mapped_column(ForeignKey("clients.id", ondelete="SET NULL"), index=True)

    client_obj = relationship("Client", back_populates="cases")
    advocate_obj = relationship("User")
    party_list = relationship("CaseParty", cascade="all, delete-orphan", back_populates="case")
    hearings = relationship("Hearing", cascade="all, delete-orphan", back_populates="case")
    tasks = relationship("Task", back_populates="case_obj", passive_deletes=True)
    notices = relationship("Notice", back_populates="case_obj", passive_deletes=True)
    documents = relationship("Document", back_populates="case_obj", cascade="all, delete-orphan")
    events = relationship("CaseEvent", cascade="all, delete-orphan", back_populates="case", order_by="CaseEvent.id.desc()")

    @property
    def client(self) -> str:
        return self.client_obj.name if self.client_obj else ""

    @property
    def advocate(self) -> str:
        return self.advocate_obj.name if self.advocate_obj else ""


class CaseParty(Base):
    __tablename__ = "case_parties"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    party_type: Mapped[str] = mapped_column(String(20), default="Petitioner")
    phone: Mapped[str] = mapped_column(String(40), default="")
    email: Mapped[str] = mapped_column(String(255), default="")
    address: Mapped[str] = mapped_column(Text, default="")
    counsel: Mapped[str] = mapped_column(String(160), default="")
    case = relationship("Case", back_populates="party_list")


class CaseEvent(Base):
    __tablename__ = "case_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    case = relationship("Case", back_populates="events")
    user = relationship("User")

    @property
    def user_name(self) -> str:
        return self.user.name if self.user else "System"
