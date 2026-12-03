from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_class import Base


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    client_id: Mapped[int | None] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    doc_type: Mapped[str] = mapped_column(String(40), default="Other")
    filename: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(80), unique=True)
    content_type: Mapped[str] = mapped_column(String(120), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    case_obj = relationship("Case", back_populates="documents")
    client_obj = relationship("Client")
    uploader = relationship("User")

    @property
    def case_no(self) -> str:
        return self.case_obj.case_no if self.case_obj else ""

    @property
    def client_name(self) -> str:
        return self.client_obj.name if self.client_obj else ""

    @property
    def uploaded_by(self) -> str:
        return self.uploader.name if self.uploader else ""
