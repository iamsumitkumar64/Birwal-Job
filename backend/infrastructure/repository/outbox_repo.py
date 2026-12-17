import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from infrastructure.repository.models import (
    EmailOutbox,
    EmailSendLog,
    HrContact,
    OutreachInbox,
    SuppressedEmail,
    User,
    WorkerHeartbeat,
)


class OutboxRepository:
    @staticmethod
    async def enqueue_inbox_event(
        session: AsyncSession,
        user_id: uuid.UUID | None,
        idempotency_key: str,
        payload: dict,
    ) -> OutreachInbox:
        """Insert a campaign intent event into outreach_inbox (idempotent)."""
        existing_stmt = select(OutreachInbox).where(OutreachInbox.idempotency_key == idempotency_key)
        existing = (await session.execute(existing_stmt)).scalar_one_or_none()
        if existing:
            return existing

        event = OutreachInbox(
            user_id=user_id,
            idempotency_key=idempotency_key,
            payload=payload,
            status="PENDING",
        )
        session.add(event)
        await session.commit()
        await session.refresh(event)
        return event

    @staticmethod
    async def reclaim_expired_leases(session: AsyncSession) -> int:
        """Reset crashed worker tasks whose lease has expired back to PENDING."""
        now = datetime.now(timezone.utc)
        stmt = (
            update(EmailOutbox)
            .where(EmailOutbox.status == "LOCKED")
            .where(EmailOutbox.locked_until < now)
            .values(status="PENDING", locked_by=None, locked_until=None)
        )
        result = await session.execute(stmt)
        await session.commit()
        return result.rowcount or 0

    @staticmethod
    async def claim_pending_inbox_events(session: AsyncSession, limit: int = 20) -> list[OutreachInbox]:
        """Claim pending inbox events using SKIP LOCKED."""
        stmt = (
            select(OutreachInbox)
            .where(OutreachInbox.status == "PENDING")
            .order_by(OutreachInbox.created_at.asc())
            .with_for_update(skip_locked=True)
            .limit(limit)
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def expand_inbox_to_outbox(session: AsyncSession, inbox: OutreachInbox) -> int:
        """
        Expand an inbox event into per-HR email_outbox rows with ON CONFLICT DO NOTHING
        to guarantee at-most-once delivery per (user_id, contact_id).
        """
        payload = inbox.payload or {}
        raw_lead_ids = payload.get("lead_ids") or []
        target_uuids = []
        for lid in raw_lead_ids:
            try:
                target_uuids.append(uuid.UUID(str(lid)))
            except ValueError:
                continue

        # Exclude contacts already SENT/BOUNCED or in suppression list
        sent_subquery = select(EmailSendLog.contact_id).where(EmailSendLog.status.in_(["SENT", "BOUNCED"]))
        if inbox.user_id:
            sent_subquery = sent_subquery.where(EmailSendLog.user_id == inbox.user_id)

        suppressed_subquery = select(SuppressedEmail.email_or_domain)

        contacts_stmt = (
            select(HrContact)
            .where(HrContact.is_verified == True)
            .where(HrContact.verification_status.in_(["VERIFIED_MAILBOX", "EXTRACTED_MX_ONLY", "CATCH_ALL"]))
            .where(HrContact.id.not_in(sent_subquery))
            .where(HrContact.email.not_in(suppressed_subquery))
        )
        if inbox.user_id:
            contacts_stmt = contacts_stmt.where(
                (HrContact.user_id == inbox.user_id) | (HrContact.user_id.is_(None))
            )
        if target_uuids:
            contacts_stmt = contacts_stmt.where(HrContact.id.in_(target_uuids))

        contacts_stmt = contacts_stmt.order_by(HrContact.discovered_at.desc())
        contacts = list((await session.execute(contacts_stmt)).scalars().all())

        inserted_count = 0
        if contacts:
            # Sort deterministically by contact_id to prevent PostgreSQL deadlocks on concurrent inserts
            ordered_contacts = sorted(contacts, key=lambda c: str(c.id))
            rows = [
                {
                    "id": uuid.uuid4(),
                    "inbox_id": inbox.id,
                    "user_id": inbox.user_id,
                    "contact_id": contact.id,
                    "recipient_email": contact.email,
                    "status": "PENDING",
                    "attempts": 0,
                    "max_attempts": 3,
                }
                for contact in ordered_contacts
            ]
            now = datetime.now(timezone.utc)
            for i in range(0, len(rows), 500):
                chunk = rows[i : i + 500]
                insert_stmt = pg_insert(EmailOutbox).values(chunk)
                stmt = insert_stmt.on_conflict_do_update(
                    constraint="uq_email_outbox_user_contact",
                    set_={
                        "inbox_id": insert_stmt.excluded.inbox_id,
                        "recipient_email": insert_stmt.excluded.recipient_email,
                        "status": "PENDING",
                        "attempts": 0,
                        "last_error": None,
                        "locked_by": None,
                        "locked_until": None,
                        "next_retry_at": now,
                    },
                    where=EmailOutbox.status.in_(["CANCELLED", "DEAD"]),
                )
                res = await session.execute(stmt)
                inserted_count += res.rowcount or 0

        inbox.status = "EXPANDED"
        inbox.processed_at = datetime.now(timezone.utc)
        await session.commit()
        return inserted_count

    @staticmethod
    async def get_active_outbox_user_ids(session: AsyncSession) -> list[uuid.UUID | None]:
        """Return distinct user_ids that have ready PENDING outbox tasks."""
        now = datetime.now(timezone.utc)
        stmt = (
            select(EmailOutbox.user_id)
            .where(EmailOutbox.status == "PENDING")
            .where(EmailOutbox.next_retry_at <= now)
            .distinct()
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def claim_user_batch(
        session: AsyncSession,
        user_id: uuid.UUID | None,
        batch_size: int,
        worker_id: str,
        lease_seconds: int = 720,
        newest_first: bool = True,
    ) -> list[EmailOutbox]:
        """Atomically claim a bounded batch of PENDING outbox items for one user."""
        if batch_size <= 0:
            return []

        now = datetime.now(timezone.utc)
        order_col = HrContact.discovered_at.desc() if newest_first else HrContact.discovered_at.asc()
        stmt = (
            select(EmailOutbox)
            .join(EmailOutbox.contact)
            .options(
                selectinload(EmailOutbox.inbox),
                selectinload(EmailOutbox.contact).selectinload(HrContact.company),
            )
            .where(EmailOutbox.status == "PENDING")
            .where(EmailOutbox.next_retry_at <= now)
        )
        if user_id is None:
            stmt = stmt.where(EmailOutbox.user_id.is_(None))
        else:
            stmt = stmt.where(EmailOutbox.user_id == user_id)

        stmt = (
            stmt.order_by(order_col, EmailOutbox.created_at.desc())
            .with_for_update(skip_locked=True, of=EmailOutbox)
            .limit(batch_size)
        )
        items = list((await session.execute(stmt)).scalars().all())

        lease_until = now + timedelta(seconds=lease_seconds)
        for item in items:
            item.status = "LOCKED"
            item.locked_by = worker_id
            item.locked_until = lease_until

        await session.commit()
        return items

    @staticmethod
    async def _upsert_send_log(
        session: AsyncSession,
        contact_id: uuid.UUID,
        user_id: uuid.UUID | None,
        recipient_email: str,
        subject_line: str,
        resume_file_name: str,
        status: str,
        error_message: str | None = None,
        sent_at: datetime | None = None,
    ) -> None:
        stmt = select(EmailSendLog).where(EmailSendLog.contact_id == contact_id)
        if user_id is None:
            stmt = stmt.where(EmailSendLog.user_id.is_(None))
        else:
            stmt = stmt.where(EmailSendLog.user_id == user_id)

        existing = (await session.execute(stmt)).scalar_one_or_none()
        if existing:
            existing.status = status
            existing.subject_line = subject_line
            existing.resume_file_name = resume_file_name
            existing.error_message = error_message
            existing.sent_at = sent_at
        else:
            session.add(
                EmailSendLog(
                    contact_id=contact_id,
                    user_id=user_id,
                    recipient_email=recipient_email,
                    subject_line=subject_line,
                    resume_file_name=resume_file_name,
                    status=status,
                    error_message=error_message,
                    sent_at=sent_at,
                )
            )

    @staticmethod
    async def mark_outbox_sent(
        session: AsyncSession,
        outbox_id: uuid.UUID,
        contact_id: uuid.UUID,
        user_id: uuid.UUID | None,
        recipient_email: str,
        subject_line: str,
        resume_file_name: str,
    ) -> None:
        """Mark outbox item SENT and sync EmailSendLog in a single transaction."""
        now = datetime.now(timezone.utc)
        await session.execute(
            update(EmailOutbox)
            .where(EmailOutbox.id == outbox_id)
            .values(status="SENT", sent_at=now, locked_by=None, locked_until=None, last_error=None)
        )
        await OutboxRepository._upsert_send_log(
            session=session,
            contact_id=contact_id,
            user_id=user_id,
            recipient_email=recipient_email,
            subject_line=subject_line,
            resume_file_name=resume_file_name,
            status="SENT",
            error_message=None,
            sent_at=now,
        )
        await session.commit()

    @staticmethod
    async def mark_outbox_retry_or_dead(
        session: AsyncSession,
        outbox_id: uuid.UUID,
        contact_id: uuid.UUID,
        user_id: uuid.UUID | None,
        recipient_email: str,
        subject_line: str,
        resume_file_name: str,
        error_message: str,
        force_dead: bool = False,
    ) -> str:
        """Increment attempts and schedule exponential backoff retry, or mark DEAD."""
        item = (await session.execute(select(EmailOutbox).where(EmailOutbox.id == outbox_id))).scalar_one_or_none()
        if not item:
            return "DEAD"

        new_attempts = (item.attempts or 0) + 1
        is_dead = force_dead or new_attempts >= (item.max_attempts or 3)

        if is_dead:
            item.status = "DEAD"
            item.attempts = new_attempts
            item.locked_by = None
            item.locked_until = None
            item.last_error = error_message
            await OutboxRepository._upsert_send_log(
                session=session,
                contact_id=contact_id,
                user_id=user_id,
                recipient_email=recipient_email,
                subject_line=subject_line,
                resume_file_name=resume_file_name,
                status="FAILED",
                error_message=error_message,
                sent_at=None,
            )
            await session.commit()
            return "DEAD"

        backoff_minutes = 5 * (2 ** (new_attempts - 1))
        item.status = "PENDING"
        item.attempts = new_attempts
        item.next_retry_at = datetime.now(timezone.utc) + timedelta(minutes=backoff_minutes)
        item.locked_by = None
        item.locked_until = None
        item.last_error = error_message
        await session.commit()
        return "PENDING"

    @staticmethod
    async def get_user_outbox_status(
        session: AsyncSession,
        user_id: uuid.UUID | None,
        daily_limit: int = 250,
    ) -> dict:
        """Return live outbox counts and daily sent quota for a user."""
        stmt = select(EmailOutbox.status, func.count(EmailOutbox.id)).group_by(EmailOutbox.status)
        if user_id is None:
            stmt = stmt.where(EmailOutbox.user_id.is_(None))
        else:
            stmt = stmt.where(EmailOutbox.user_id == user_id)

        rows = (await session.execute(stmt)).all()
        counts = {status: count for status, count in rows}

        inbox_stmt = select(func.count(OutreachInbox.id)).where(OutreachInbox.status == "PENDING")
        if user_id is None:
            inbox_stmt = inbox_stmt.where(OutreachInbox.user_id.is_(None))
        else:
            inbox_stmt = inbox_stmt.where(OutreachInbox.user_id == user_id)
        pending_inbox = (await session.execute(inbox_stmt)).scalar() or 0

        now = datetime.now(timezone.utc)
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        daily_stmt = (
            select(func.count(EmailSendLog.id))
            .where(EmailSendLog.status == "SENT")
            .where(EmailSendLog.sent_at >= start_of_day)
        )
        if user_id is not None:
            daily_stmt = daily_stmt.where(EmailSendLog.user_id == user_id)
        daily_sent = (await session.execute(daily_stmt)).scalar() or 0

        cooldown_until = None
        circuit_breaker_reason = None
        min_delay_seconds = 35
        max_delay_seconds = 75
        resolved_daily_limit = daily_limit if daily_limit is not None else 250
        if user_id is not None:
            u_row = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
            if u_row:
                if u_row.daily_limit is not None:
                    resolved_daily_limit = u_row.daily_limit
                min_delay_seconds = max(35, u_row.min_delay_seconds or 35)
                max_delay_seconds = max(min_delay_seconds, u_row.max_delay_seconds or 75)
                if u_row.cooldown_until and u_row.cooldown_until > now:
                    cooldown_until = u_row.cooldown_until.isoformat()
                    circuit_breaker_reason = u_row.circuit_breaker_reason

        retry_stmt = (
            select(func.min(EmailOutbox.next_retry_at))
            .where(EmailOutbox.status == "PENDING")
            .where(EmailOutbox.next_retry_at > now)
        )
        if user_id is None:
            retry_stmt = retry_stmt.where(EmailOutbox.user_id.is_(None))
        else:
            retry_stmt = retry_stmt.where(EmailOutbox.user_id == user_id)
        next_retry_dt = (await session.execute(retry_stmt)).scalar()
        next_retry_at = next_retry_dt.isoformat() if next_retry_dt else None

        hb = (
            await session.execute(
                select(WorkerHeartbeat).where(WorkerHeartbeat.worker_name == "outreach_cron")
            )
        ).scalar_one_or_none()
        cron_data = OutboxRepository.serialize_worker_heartbeat(hb, now=now)

        return {
            "pending_inbox": pending_inbox,
            "pending": counts.get("PENDING", 0),
            "locked": counts.get("LOCKED", 0),
            "sent": counts.get("SENT", 0),
            "dead": counts.get("DEAD", 0),
            "cancelled": counts.get("CANCELLED", 0),
            "daily_sent": daily_sent,
            "daily_limit": resolved_daily_limit,
            "min_delay_seconds": min_delay_seconds,
            "max_delay_seconds": max_delay_seconds,
            "next_retry_at": next_retry_at,
            "cooldown_until": cooldown_until,
            "circuit_breaker_reason": circuit_breaker_reason,
            "cron": cron_data,
        }

    @staticmethod
    def serialize_worker_heartbeat(hb: WorkerHeartbeat | None, now: datetime | None = None) -> dict | None:
        """Convert a WorkerHeartbeat row into a frontend-friendly status dict."""
        if not hb:
            return None
        ref_now = now or datetime.now(timezone.utc)
        interval = hb.interval_seconds or 120
        stale_cutoff = interval * 2 + 45
        is_stale = hb.updated_at is not None and (ref_now - hb.updated_at).total_seconds() > stale_cutoff
        effective_status = "OFFLINE" if is_stale else hb.status

        idle_seconds = None
        if effective_status == "IDLE" and hb.last_finished_at:
            idle_seconds = max(0, int((ref_now - hb.last_finished_at).total_seconds()))

        next_run_in_seconds = None
        if effective_status == "IDLE" and hb.next_run_at:
            next_run_in_seconds = max(0, int((hb.next_run_at - ref_now).total_seconds()))

        return {
            "worker_name": hb.worker_name,
            "worker_id": hb.worker_id,
            "status": effective_status,
            "interval_seconds": interval,
            "max_batch_per_tick": hb.max_batch_per_tick,
            "last_started_at": hb.last_started_at.isoformat() if hb.last_started_at else None,
            "last_finished_at": hb.last_finished_at.isoformat() if hb.last_finished_at else None,
            "next_run_at": hb.next_run_at.isoformat() if hb.next_run_at else None,
            "idle_seconds": idle_seconds,
            "next_run_in_seconds": next_run_in_seconds,
            "last_sent_count": hb.last_sent_count or 0,
            "last_failed_count": hb.last_failed_count or 0,
            "active_users_count": hb.active_users_count or 0,
            "updated_at": hb.updated_at.isoformat() if hb.updated_at else None,
        }

    @staticmethod
    async def upsert_worker_heartbeat(
        session: AsyncSession,
        worker_name: str,
        worker_id: str,
        status: str,
        interval_seconds: int,
        max_batch_per_tick: int,
        last_started_at: datetime | None = None,
        last_finished_at: datetime | None = None,
        next_run_at: datetime | None = None,
        last_sent_count: int | None = None,
        last_failed_count: int | None = None,
        active_users_count: int | None = None,
    ) -> dict:
        """Upsert worker heartbeat state and return serialized cron metadata."""
        now = datetime.now(timezone.utc)
        hb = (
            await session.execute(select(WorkerHeartbeat).where(WorkerHeartbeat.worker_name == worker_name))
        ).scalar_one_or_none()
        if not hb:
            hb = WorkerHeartbeat(worker_name=worker_name)
            session.add(hb)

        hb.worker_id = worker_id
        hb.status = status
        hb.interval_seconds = interval_seconds
        hb.max_batch_per_tick = max_batch_per_tick
        if last_started_at is not None:
            hb.last_started_at = last_started_at
        if last_finished_at is not None:
            hb.last_finished_at = last_finished_at
        hb.next_run_at = next_run_at
        if last_sent_count is not None:
            hb.last_sent_count = last_sent_count
        if last_failed_count is not None:
            hb.last_failed_count = last_failed_count
        if active_users_count is not None:
            hb.active_users_count = active_users_count
        hb.updated_at = now

        await session.commit()
        await session.refresh(hb)
        return OutboxRepository.serialize_worker_heartbeat(hb, now=now) or {}

    @staticmethod
    async def cancel_user_outbox(session: AsyncSession, user_id: uuid.UUID | None) -> int:
        """Cancel all PENDING inbox and outbox tasks for a user."""
        inbox_stmt = update(OutreachInbox).where(OutreachInbox.status == "PENDING")
        outbox_stmt = update(EmailOutbox).where(EmailOutbox.status == "PENDING")
        if user_id is None:
            inbox_stmt = inbox_stmt.where(OutreachInbox.user_id.is_(None))
            outbox_stmt = outbox_stmt.where(EmailOutbox.user_id.is_(None))
        else:
            inbox_stmt = inbox_stmt.where(OutreachInbox.user_id == user_id)
            outbox_stmt = outbox_stmt.where(EmailOutbox.user_id == user_id)

        await session.execute(inbox_stmt.values(status="CANCELLED"))
        res = await session.execute(outbox_stmt.values(status="CANCELLED"))
        await session.commit()
        return res.rowcount or 0

    @staticmethod
    async def release_locked_items(session: AsyncSession, outbox_ids: list[uuid.UUID]) -> int:
        """Release unprocessed LOCKED outbox rows back to PENDING without incrementing attempts."""
        if not outbox_ids:
            return 0
        res = await session.execute(
            update(EmailOutbox)
            .where(EmailOutbox.id.in_(outbox_ids))
            .where(EmailOutbox.status == "LOCKED")
            .values(status="PENDING", locked_by=None, locked_until=None)
        )
        await session.commit()
        return res.rowcount or 0

