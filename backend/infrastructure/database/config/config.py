from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
from collections.abc import AsyncGenerator, Generator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base, sessionmaker

DEFAULT_DEV_JWT_SECRET = "job-mail-sender-jwt-secret-key-prod-super-secure-2026"


class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    DB_USER: str = "postgres"
    DB_PASSWORD: str = "postgres123"
    DB_NAME: str = "job_mail_sender"
    FORWARD_DB_PORT: int = 5435
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres123@localhost:5435/job_mail_sender"

    FORWARD_BACKEND_PORT: int = 8005
    PGADMIN_FORWARD_PORT: int = 8085
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    JWT_SECRET_KEY: str = DEFAULT_DEV_JWT_SECRET
    ENCRYPTION_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7

    RESUME_PATH: str = "assets/resumes/resume.pdf"
    MAIL_USERNAME: str = ""
    MAIL_PASSWORD: str = ""
    MAIL_FROM: str = ""
    MAIL_PORT: int = 587
    MAIL_SERVER: str = "smtp.gmail.com"
    MAIL_FROM_NAME: str = "Job Applicant"
    USE_MAILPIT: bool = False
    MAILPIT_HOST: str = "localhost"
    MAILPIT_PORT: int = 1025
    SENDER_NAME: str = "Job Applicant"
    SENDER_PHONE: str = ""
    SENDER_PORTFOLIO: str = ""
    SENDER_LINKEDIN: str = ""
    SENDER_GITHUB: str = ""

    ENABLE_SMTP_PROBE: bool = True
    SMTP_PROBE_TIMEOUT: float = 5.0
    MIN_HR_CONFIDENCE_SCORE: int = 75
    SERPER_API_KEY: str = ""
    GOOGLE_CSE_KEY: str = ""
    GOOGLE_CSE_CX: str = ""
    SEARXNG_URL: str = ""
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    def validate_production_secrets(self) -> None:
        if self.ENVIRONMENT.lower() in {"production", "prod"}:
            if not self.JWT_SECRET_KEY or self.JWT_SECRET_KEY == DEFAULT_DEV_JWT_SECRET or len(self.JWT_SECRET_KEY) < 32:
                raise RuntimeError("Insecure JWT_SECRET_KEY in production. Set a >=32-char secret.")


settings = Settings()
Base = declarative_base()


def _build_async_db_config(raw_url: str) -> tuple[str, dict]:
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://"):]
    parsed = urlparse(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    connect_args: dict = {}
    sslmode_vals = query.pop("sslmode", [])
    query.pop("channel_binding", None)
    if sslmode_vals and sslmode_vals[0].lower() in {"require", "verify-ca", "verify-full"}:
        connect_args["ssl"] = "require"
    return urlunparse(parsed._replace(query=urlencode(query, doseq=True))), connect_args


def _build_sync_db_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://"):]
    if url.startswith("postgresql+asyncpg://"):
        return "postgresql+psycopg2://" + url[len("postgresql+asyncpg://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


_async_db_url, _async_connect_args = _build_async_db_config(settings.DATABASE_URL)
_sync_db_url = _build_sync_db_url(settings.DATABASE_URL)

async_engine = create_async_engine(_async_db_url, echo=False, pool_pre_ping=True, pool_recycle=300, pool_size=3, max_overflow=5, connect_args=_async_connect_args)
AsyncSessionLocal = async_sessionmaker(bind=async_engine, class_=AsyncSession, autocommit=False, autoflush=False, expire_on_commit=False)

sync_engine = create_engine(_sync_db_url, echo=False, pool_pre_ping=True, pool_recycle=300, pool_size=2, max_overflow=3)
SyncSessionLocal = sessionmaker(bind=sync_engine, autocommit=False, autoflush=False)


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


def get_sync_session() -> Generator:
    session = SyncSessionLocal()
    try:
        yield session
    finally:
        session.close()
