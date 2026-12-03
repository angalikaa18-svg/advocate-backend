from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_class import Base


class MonitoringSource(Base):
    __tablename__ = "monitoring_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(200))
    scope: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(15), default="ok")  # ok | captcha | failed
    last_run: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str] = mapped_column(Text, default="")
    logs = relationship("MonitoringLog", cascade="all, delete-orphan", order_by="MonitoringLog.id.desc()")


class MonitoringLog(Base):
    __tablename__ = "monitoring_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("monitoring_sources.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(15))
    message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
