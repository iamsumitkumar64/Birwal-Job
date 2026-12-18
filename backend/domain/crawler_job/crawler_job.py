import uuid
from datetime import datetime
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector

from infrastructure.database.config.config import Base

class CrawlerJob(Base):
    __tablename__ = "crawler_jobs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(50), default="RUNNING", index=True)  # RUNNING, COMPLETED, FAILED, STOPPED
    roles: Mapped[str | None] = mapped_column(Text, nullable=True)
    cities: Mapped[str | None] = mapped_column(Text, nullable=True)
    days_old: Mapped[int] = mapped_column(Integer, default=7)
    target_leads: Mapped[int] = mapped_column(Integer, default=500)
    export_excel_after: Mapped[bool] = mapped_column(Boolean, default=True)
    scraped_leads: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
