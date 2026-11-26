from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from infrastructure.repository.models import Company

class CompanyRepository:
    @staticmethod
    async def get_by_domain(session: AsyncSession, domain: str) -> Company | None:
        stmt = select(Company).where(Company.domain == domain.lower())
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def get_or_create(
        session: AsyncSession,
        domain: str,
        name: str,
        career_page_url: str | None = None,
        city: str | None = None,
        size_range: str = "1-50",
        retention_score: float = 70.0,
    ) -> Company:
        existing = await CompanyRepository.get_by_domain(session, domain)
        if existing:
            # Update fields if new data is available
            if career_page_url and not existing.career_page_url:
                existing.career_page_url = career_page_url
            if city and not existing.city:
                existing.city = city
            await session.commit()
            return existing

        company = Company(
            domain=domain.lower(),
            name=name.strip(),
            career_page_url=career_page_url,
            city=city,
            size_range=size_range,
            retention_score=retention_score,
        )
        session.add(company)
        await session.commit()
        await session.refresh(company)
        return company

    @staticmethod
    async def is_blacklisted(session: AsyncSession, domain: str) -> bool:
        stmt = select(Company.is_blacklisted).where(Company.domain == domain.lower())
        result = await session.execute(stmt)
        blacklisted = result.scalar_one_or_none()
        return bool(blacklisted)

