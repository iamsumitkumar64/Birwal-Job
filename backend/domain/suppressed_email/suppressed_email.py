import uuid
from datetime import datetime
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector

from infrastructure.database.config.config import Base

class SuppressedEmail(Base):
    __tablename__ = "suppressed_emails"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email_or_domain: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    is_domain: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    source: Mapped[str] = mapped_column(String(50), default="bounce_dsn")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
