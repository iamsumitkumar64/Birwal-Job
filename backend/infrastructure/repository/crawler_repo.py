import uuid
import json
from datetime import datetime, timezone
from sqlalchemy import select, desc, update
from sqlalchemy.ext.asyncio import AsyncSession
from infrastructure.repository.models import CrawlerJob

class CrawlerRepository:
    @staticmethod
    async def get_active_job(session: AsyncSession) -> CrawlerJob | None:
        """Find the currently queued or running crawler job in the database if any."""
        stmt = (
            select(CrawlerJob)
            .where(CrawlerJob.status.in_(["QUEUED", "RUNNING"]))
            .order_by(desc(CrawlerJob.started_at))
            .limit(1)
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def get_latest_job(session: AsyncSession) -> CrawlerJob | None:
        """Find the most recent crawler job regardless of status."""
        stmt = select(CrawlerJob).order_by(desc(CrawlerJob.started_at)).limit(1)
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @staticmethod
    async def create_job(
        session: AsyncSession,
        user_id: uuid.UUID | None,
        roles: list[str],
        cities: list[str],
        target_leads: int,
        days_old: int = 7,
        export_excel_after: bool = True,
        status: str = "QUEUED",
    ) -> CrawlerJob:
        job = CrawlerJob(
            user_id=user_id,
            status=status,
            roles=json.dumps(roles),
            cities=json.dumps(cities),
            days_old=days_old,
            target_leads=target_leads,
            export_excel_after=export_excel_after,
            scraped_leads=0,
            started_at=datetime.now(timezone.utc),
        )
        session.add(job)
        await session.commit()
        await session.refresh(job)
        return job

    @staticmethod
    async def claim_next_queued_job(session: AsyncSession) -> CrawlerJob | None:
        """Atomically claim the oldest QUEUED crawler job and mark it RUNNING."""
        stmt = (
            select(CrawlerJob)
            .where(CrawlerJob.status == "QUEUED")
            .order_by(CrawlerJob.started_at.asc())
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        job = (await session.execute(stmt)).scalar_one_or_none()
        if not job:
            return None
        job.status = "RUNNING"
        job.started_at = datetime.now(timezone.utc)
        await session.commit()
        await session.refresh(job)
        return job

    @staticmethod
    async def is_job_stopped(session: AsyncSession, job_id: uuid.UUID) -> bool:
        """Check if a job was cancelled/stopped via the web API."""
        stmt = select(CrawlerJob.status).where(CrawlerJob.id == job_id)
        status_val = (await session.execute(stmt)).scalar_one_or_none()
        return status_val in {"STOPPED", "FAILED", "COMPLETED"}

    @staticmethod
    async def mark_completed(
        session: AsyncSession,
        job_id: uuid.UUID,
        scraped_leads: int,
    ) -> None:
        stmt = select(CrawlerJob).where(CrawlerJob.id == job_id)
        res = await session.execute(stmt)
        job = res.scalar_one_or_none()
        if job:
            job.status = "COMPLETED"
            job.scraped_leads = scraped_leads
            job.completed_at = datetime.now(timezone.utc)
            await session.commit()

    @staticmethod
    async def mark_failed(
        session: AsyncSession,
        job_id: uuid.UUID,
        error_message: str,
    ) -> None:
        stmt = select(CrawlerJob).where(CrawlerJob.id == job_id)
        res = await session.execute(stmt)
        job = res.scalar_one_or_none()
        if job:
            job.status = "FAILED"
            job.error_message = error_message
            job.completed_at = datetime.now(timezone.utc)
            await session.commit()

    @staticmethod
    async def mark_stopped(
        session: AsyncSession,
        job_id: uuid.UUID,
        reason: str = "Cancelled by user",
    ) -> None:
        stmt = select(CrawlerJob).where(CrawlerJob.id == job_id)
        res = await session.execute(stmt)
        job = res.scalar_one_or_none()
        if job:
            job.status = "STOPPED"
            job.error_message = reason
            job.completed_at = datetime.now(timezone.utc)
            await session.commit()

    @staticmethod
    async def cancel_all_running(
        session: AsyncSession,
        reason: str = "Cancelled by user",
    ) -> int:
        stmt = (
            update(CrawlerJob)
            .where(CrawlerJob.status.in_(["QUEUED", "RUNNING"]))
            .values(
                status="STOPPED",
                error_message=reason,
                completed_at=datetime.now(timezone.utc),
            )
        )
        res = await session.execute(stmt)
        await session.commit()
        return res.rowcount

    @staticmethod
    async def reset_dangling_jobs(session: AsyncSession) -> None:
        """Mark any dangling RUNNING jobs as STOPPED during startup."""
        stmt = (
            update(CrawlerJob)
            .where(CrawlerJob.status == "RUNNING")
            .values(
                status="STOPPED",
                error_message="Job interrupted by server restart",
                completed_at=datetime.now(timezone.utc),
            )
        )
        await session.execute(stmt)
        await session.commit()
