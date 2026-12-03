from datetime import date

from sqlalchemy import Date, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base_class import Base


class Judge(Base):
    __tablename__ = "judges"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), unique=True)
    court: Mapped[str] = mapped_column(String(200))
    adjournment: Mapped[float] = mapped_column(Float, default=0)
    disposal: Mapped[int] = mapped_column(Integer, default=0)


class CourtStat(Base):
    __tablename__ = "court_stats"
    id: Mapped[int] = mapped_column(primary_key=True)
    court: Mapped[str] = mapped_column(String(120), unique=True)
    avg_days: Mapped[int] = mapped_column(Integer, default=0)


class CauseListEntry(Base):
    __tablename__ = "cause_list_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    list_date: Mapped[date] = mapped_column(Date, index=True)
    item: Mapped[int] = mapped_column(Integer)
    case_no: Mapped[str] = mapped_column(String(80))
    parties: Mapped[str] = mapped_column(String(400))
    bench: Mapped[str] = mapped_column(String(60))
    purpose: Mapped[str] = mapped_column(String(80), default="")
