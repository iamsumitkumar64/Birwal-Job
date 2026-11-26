from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from infrastructure.repository.models import DiscoveredSource


class SourceRepository:
    @staticmethod
    async def get_top_healthy_domains(session: AsyncSession, limit: int = 10) -> list[DiscoveredSource]:
        stmt = (
            select(DiscoveredSource)
            .where(DiscoveredSource.health_score >= 25.0)
            .order_by(DiscoveredSource.health_score.desc(), DiscoveredSource.last_seen_at.desc())
            .limit(limit)
        )
        return list((await session.execute(stmt)).scalars().all())

    @staticmethod
    async def record_outcome(
        session: AsyncSession,
        domain: str,
        sample_url: str | None = None,
        valid_emails: int = 0,
        blocked: bool = False,
    ) -> DiscoveredSource:
        clean_dom = domain.strip().lower().removeprefix("www.")
        row = (
            await session.execute(select(DiscoveredSource).where(DiscoveredSource.domain == clean_dom))
        ).scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if not row:
            row = DiscoveredSource(
                domain=clean_dom,
                sample_url=sample_url,
                pages_crawled=1,
                valid_hr_emails_found=valid_emails,
                blocked_count=1 if blocked else 0,
                health_score=65.0 if valid_emails > 0 else (20.0 if blocked else 45.0),
                last_seen_at=now,
            )
            session.add(row)
        else:
            row.pages_crawled += 1
            row.valid_hr_emails_found += valid_emails
            if sample_url:
                row.sample_url = sample_url
            row.last_seen_at = now
            if blocked:
                row.blocked_count += 1
                row.health_score = max(0.0, row.health_score - 20.0)
            elif valid_emails > 0:
                row.health_score = min(100.0, row.health_score + 10.0 * valid_emails)
            else:
                row.health_score = max(10.0, row.health_score - 3.0)
        await session.commit()
        return row

