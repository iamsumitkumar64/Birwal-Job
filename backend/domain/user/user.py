import uuid
from datetime import datetime
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector

from infrastructure.database.config.config import Base

class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    resume_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    resume_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    
    # Persistent Candidate Profile & Outreach Links
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    portfolio_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    github_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    linkedin_url: Mapped[str | None] = mapped_column(String(300), nullable=True)

    # Persistent SMTP & Safeguard Preferences
    smtp_host: Mapped[str | None] = mapped_column(String(150), default="smtp.gmail.com", nullable=True)
    smtp_port: Mapped[int | None] = mapped_column(Integer, default=587, nullable=True)
    smtp_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    smtp_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    daily_limit: Mapped[int | None] = mapped_column(Integer, default=250, nullable=True)
    min_delay_seconds: Mapped[int | None] = mapped_column(Integer, default=35, nullable=True)
    max_delay_seconds: Mapped[int | None] = mapped_column(Integer, default=75, nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    circuit_breaker_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    job_portals: Mapped[str | None] = mapped_column(Text, default="getclera.com, wellfound.com, naukri.com", nullable=True)
    discovery_roles: Mapped[str | None] = mapped_column(Text, default="Full Stack Developer, Node.js Developer, MERN Developer", nullable=True)
    discovery_cities: Mapped[str | None] = mapped_column(Text, default="Bengaluru, Noida, Gurugram, Remote", nullable=True)
    discovery_target_leads: Mapped[int | None] = mapped_column(Integer, default=50, nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    contacts: Mapped[list["HrContact"]] = relationship("HrContact", back_populates="user")
    send_logs: Mapped[list["EmailSendLog"]] = relationship("EmailSendLog", back_populates="user", cascade="all, delete-orphan")
    templates: Mapped[list["EmailTemplate"]] = relationship("EmailTemplate", back_populates="user", cascade="all, delete-orphan")
