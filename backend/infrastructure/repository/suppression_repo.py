from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from infrastructure.repository.models import SuppressedEmail


class SuppressionRepository:
    @staticmethod
    async def is_suppressed(session: AsyncSession, email: str) -> tuple[bool, str | None]:
        clean = email.strip().lower()
        if "@" not in clean:
            return True, "Invalid email"
        domain = clean.rsplit("@", 1)[1]
        row = (
            await session.execute(
                select(SuppressedEmail).where(
                    (SuppressedEmail.email_or_domain == clean) | (SuppressedEmail.email_or_domain == domain)
                )
            )
        ).scalar_one_or_none()
        return (True, row.reason) if row else (False, None)

    @staticmethod
    async def add_suppression(
        session: AsyncSession,
        email_or_domain: str,
        reason: str,
        source: str = "bounce_dsn",
        is_domain: bool = False,
    ) -> None:
        clean = email_or_domain.strip().lower()
        if not clean:
            return
        stmt = (
            pg_insert(SuppressedEmail)
            .values(email_or_domain=clean, is_domain=is_domain, reason=reason[:255], source=source)
            .on_conflict_do_nothing(index_elements=["email_or_domain"])
        )
        await session.execute(stmt)
        await session.commit()
