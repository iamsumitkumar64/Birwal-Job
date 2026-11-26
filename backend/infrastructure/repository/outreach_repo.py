import uuid
from datetime import datetime, timezone
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from infrastructure.repository.models import EmailSendLog, HrContact

class OutreachRepository:
    @staticmethod
    async def get_daily_sent_count(session: AsyncSession, user_id: uuid.UUID | None = None) -> int:
        """Count emails successfully sent today (optionally scoped to user_id)."""
        now = datetime.now(timezone.utc)
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)

        stmt = (
            select(func.count(EmailSendLog.id))
            .where(EmailSendLog.status == "SENT")
            .where(EmailSendLog.sent_at >= start_of_day)
        )
        if user_id:
            stmt = stmt.where(EmailSendLog.user_id == user_id)

        result = await session.execute(stmt)
        return result.scalar() or 0

    @staticmethod
    async def get_last_sent_at(session: AsyncSession, user_id: uuid.UUID | None = None) -> datetime | None:
        """Return the most recent SENT timestamp so restarts never burst immediately."""
        stmt = select(func.max(EmailSendLog.sent_at)).where(EmailSendLog.status == "SENT")
        if user_id:
            stmt = stmt.where(EmailSendLog.user_id == user_id)
        return (await session.execute(stmt)).scalar_one_or_none()

    @staticmethod
    async def get_next_pending_lead(
        session: AsyncSession,
        user_id: uuid.UUID | None = None,
        target_ids: list[uuid.UUID] | None = None,
    ) -> HrContact | None:
        """
        Fetch the next verified HR contact who has NEVER been sent an email.
        Uses FOR UPDATE SKIP LOCKED to prevent race conditions across parallel runs.
        """
        # Subquery of contact_ids already sent
        sent_subquery = (
            select(EmailSendLog.contact_id)
            .where(EmailSendLog.status.in_(["SENT", "IN_PROGRESS"]))
        )
        if user_id:
            sent_subquery = sent_subquery.where(EmailSendLog.user_id == user_id)

        stmt = (
            select(HrContact)
            .options(selectinload(HrContact.company))
            .where(HrContact.is_verified == True)
            .where(HrContact.id.not_in(sent_subquery))
        )
        if user_id:
            stmt = stmt.where((HrContact.user_id == user_id) | (HrContact.user_id.is_(None)))
        if target_ids:
            stmt = stmt.where(HrContact.id.in_(target_ids))

        stmt = stmt.order_by(HrContact.discovered_at.desc()).with_for_update(skip_locked=True).limit(1)
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def mark_in_progress(
        session: AsyncSession,
        contact_id: uuid.UUID,
        recipient_email: str,
        subject_line: str,
        resume_file_name: str,
        user_id: uuid.UUID | None = None,
    ) -> EmailSendLog:
        """Mark contact as IN_PROGRESS before sending to avoid concurrent attempts."""
        stmt = select(EmailSendLog).where(EmailSendLog.contact_id == contact_id)
        result = await session.execute(stmt)
        existing = result.scalar_one_or_none()

        if existing:
            existing.status = "IN_PROGRESS"
            existing.subject_line = subject_line
            existing.resume_file_name = resume_file_name
            if user_id:
                existing.user_id = user_id
            await session.commit()
            return existing

        log = EmailSendLog(
            contact_id=contact_id,
            user_id=user_id,
            recipient_email=recipient_email,
            subject_line=subject_line,
            resume_file_name=resume_file_name,
            status="IN_PROGRESS",
        )
        session.add(log)
        await session.commit()
        await session.refresh(log)
        return log

    @staticmethod
    async def mark_sent(
        session: AsyncSession,
        contact_id: uuid.UUID,
        recipient_email: str,
        subject_line: str,
        resume_file_name: str,
        user_id: uuid.UUID | None = None,
    ) -> EmailSendLog:
        """Mark contact as SENT upon successful delivery."""
        stmt = select(EmailSendLog).where(EmailSendLog.contact_id == contact_id)
        result = await session.execute(stmt)
        existing = result.scalar_one_or_none()

        now = datetime.now(timezone.utc)
        if existing:
            existing.status = "SENT"
            existing.sent_at = now
            existing.error_message = None
            if user_id:
                existing.user_id = user_id
            await session.commit()
            return existing

        log = EmailSendLog(
            contact_id=contact_id,
            user_id=user_id,
            recipient_email=recipient_email,
            subject_line=subject_line,
            resume_file_name=resume_file_name,
            status="SENT",
            sent_at=now,
        )
        session.add(log)
        await session.commit()
        await session.refresh(log)
        return log

    @staticmethod
    async def mark_failed(
        session: AsyncSession,
        contact_id: uuid.UUID,
        error_message: str,
    ) -> EmailSendLog | None:
        """Mark email delivery as FAILED with error message."""
        stmt = select(EmailSendLog).where(EmailSendLog.contact_id == contact_id)
        result = await session.execute(stmt)
        existing = result.scalar_one_or_none()

        if existing:
            existing.status = "FAILED"
            existing.error_message = error_message
            await session.commit()
            return existing
        return None

