import uuid
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=6)
    full_name: str | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UpdateProfileRequest(BaseModel):
    full_name: str | None = None
    phone: str | None = None
    portfolio_url: str | None = None
    github_url: str | None = None
    linkedin_url: str | None = None
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_email: str | None = None
    smtp_password: str | None = None
    daily_limit: int | None = Field(default=None, ge=1, le=1000)
    min_delay_seconds: int | None = Field(default=None, ge=35)
    max_delay_seconds: int | None = Field(default=None, ge=35)
    job_portals: str | None = None
    discovery_roles: str | None = None
    discovery_cities: str | None = None
    discovery_target_leads: int | None = None


class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None = None
    resume_path: str | None = None
    resume_filename: str | None = None
    phone: str | None = None
    portfolio_url: str | None = None
    github_url: str | None = None
    linkedin_url: str | None = None
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_email: str | None = None
    has_smtp_password: bool = False
    daily_limit: int | None = None
    min_delay_seconds: int | None = None
    max_delay_seconds: int | None = None
    job_portals: str | None = "getclera.com, wellfound.com, naukri.com"
    discovery_roles: str | None = "Full Stack Developer, Node.js Developer, MERN Developer"
    discovery_cities: str | None = "Bengaluru, Noida, Gurugram, Remote"
    discovery_target_leads: int | None = 50
    created_at: datetime

    @classmethod
    def from_user(cls, user) -> "UserResponse":
        raw_portals = getattr(user, "job_portals", None)
        raw_roles = getattr(user, "discovery_roles", None)
        raw_cities = getattr(user, "discovery_cities", None)
        raw_target = getattr(user, "discovery_target_leads", None)
        return cls(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            resume_path=user.resume_path,
            resume_filename=user.resume_filename,
            phone=user.phone,
            portfolio_url=user.portfolio_url,
            github_url=user.github_url,
            linkedin_url=user.linkedin_url,
            smtp_host=user.smtp_host,
            smtp_port=user.smtp_port,
            smtp_email=user.smtp_email,
            has_smtp_password=bool(user.smtp_password),
            daily_limit=user.daily_limit,
            min_delay_seconds=user.min_delay_seconds,
            max_delay_seconds=user.max_delay_seconds,
            job_portals=raw_portals if isinstance(raw_portals, str) and raw_portals else "getclera.com, wellfound.com, naukri.com",
            discovery_roles=raw_roles if isinstance(raw_roles, str) and raw_roles else "Full Stack Developer, Node.js Developer, MERN Developer",
            discovery_cities=raw_cities if isinstance(raw_cities, str) and raw_cities else "Bengaluru, Noida, Gurugram, Remote",
            discovery_target_leads=raw_target if isinstance(raw_target, int) and not isinstance(raw_target, bool) else 50,
            created_at=user.created_at,
        )


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
