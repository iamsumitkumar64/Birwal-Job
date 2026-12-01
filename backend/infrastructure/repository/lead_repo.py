import uuid
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from infrastructure.repository.models import HrContact

class LeadRepository:
    @staticmethod
    async def get_by_email(session: AsyncSession, email: str) -> HrContact | None:
        stmt = select(HrContact).where(HrContact.email == email.strip().lower())
        result = await session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    async def save_lead(
        session: AsyncSession,
        company_id: uuid.UUID,
        email: str,
        full_name: str | None = None,
        role_title: str = "HR / Talent Acquisition",
        source_type: str = "career_page",
        source_url: str | None = None,
        is_verified: bool = True,
        user_id: uuid.UUID | None = None,
    ) -> HrContact | None:
        clean_email = email.strip().lower()
        existing = await LeadRepository.get_by_email(session, clean_email)
        if existing:
            return existing

        lead = HrContact(
            company_id=company_id,
            user_id=user_id,
            email=clean_email,
            full_name=full_name.strip() if full_name else None,
            role_title=role_title.strip() if role_title else "HR / Talent Acquisition",
            source_type=source_type,
            source_url=source_url,
            is_verified=is_verified,
        )
        session.add(lead)
        await session.commit()
        await session.refresh(lead)
        return lead

    @staticmethod
    async def count_leads(session: AsyncSession) -> int:
        stmt = select(func.count(HrContact.id))
        result = await session.execute(stmt)
        return result.scalar() or 0

    @staticmethod
    async def get_verified_leads(
        session: AsyncSession,
        limit: int = 10000,
        offset: int = 0
    ) -> list[HrContact]:
        stmt = (
            select(HrContact)
            .options(
                selectinload(HrContact.company),
                selectinload(HrContact.send_log)
            )
            .where(HrContact.is_verified == True)
            .order_by(HrContact.discovered_at.asc())
            .offset(offset)
            .limit(limit)
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    @staticmethod
    async def search_leads(
        session: AsyncSession,
        q: str | None = None,
        city: str | None = None,
        status: str | None = None,
        verification_status: str | None = None,
        page: int = 1,
        page_size: int = 25,
        sort_by: str = "discovered_at",
        sort_order: str = "desc",
        user_id: uuid.UUID | None = None,
    ) -> tuple[int, list[HrContact]]:
        from infrastructure.repository.models import Company, EmailOutbox, EmailSendLog
        from sqlalchemy import and_

        count_stmt = (
            select(func.count(HrContact.id))
            .select_from(HrContact)
            .join(Company, HrContact.company_id == Company.id)
            .outerjoin(EmailSendLog, HrContact.id == EmailSendLog.contact_id)
        )

        data_stmt = (
            select(HrContact)
            .join(Company, HrContact.company_id == Company.id)
            .outerjoin(EmailSendLog, HrContact.id == EmailSendLog.contact_id)
            .options(
                selectinload(HrContact.company),
                selectinload(HrContact.send_log),
            )
        )

        conditions = []
        if user_id:
            conditions.append((HrContact.user_id == user_id) | (HrContact.user_id.is_(None)))

        if q and q.strip():
            term = f"%{q.strip()}%"
            conditions.append(
                (HrContact.email.ilike(term))
                | (HrContact.full_name.ilike(term))
                | (HrContact.role_title.ilike(term))
                | (Company.name.ilike(term))
                | (Company.domain.ilike(term))
            )

        if city and city.strip() and city.lower() != "all":
            conditions.append(Company.city.ilike(f"%{city.strip()}%"))

        if status and status.upper() != "ALL":
            st = status.upper()
            if st == "SENT":
                conditions.append(EmailSendLog.status == "SENT")
            elif st == "FAILED":
                failed_outbox_ids = select(EmailOutbox.contact_id).where(
                    EmailOutbox.last_error.is_not(None),
                    EmailOutbox.status.in_(["DEAD", "CANCELLED"]),
                )
                conditions.append((EmailSendLog.status == "FAILED") | (HrContact.id.in_(failed_outbox_ids)))
            elif st == "BOUNCED":
                conditions.append((EmailSendLog.status == "BOUNCED") | (HrContact.verification_status == "BOUNCED"))
            elif st in ("BLOCKED", "SUPPRESSED"):
                conditions.append((HrContact.verification_status == "BLOCKED") | (HrContact.is_verified.is_(False)))
            elif st in ("QUEUED", "IN_PROGRESS"):
                queued_outbox_ids = select(EmailOutbox.contact_id).where(
                    EmailOutbox.status.in_(["PENDING", "LOCKED"]),
                )
                conditions.append((EmailSendLog.status == "IN_PROGRESS") | (HrContact.id.in_(queued_outbox_ids)))
            elif st in ("READY", "PENDING_INBOX", "PENDING", "NOT_SENT"):
                conditions.append(
                    ((EmailSendLog.id.is_(None)) | (EmailSendLog.status == "PENDING"))
                    & (HrContact.verification_status.notin_(["BLOCKED", "BOUNCED", "INVALID_MAILBOX"]))
                    & (HrContact.is_verified.is_(True))
                )

        if verification_status and verification_status.upper() != "ALL":
            conditions.append(HrContact.verification_status == verification_status.upper())

        if conditions:
            count_stmt = count_stmt.where(and_(*conditions))
            data_stmt = data_stmt.where(and_(*conditions))

        total_res = await session.execute(count_stmt)
        total = total_res.scalar() or 0

        if sort_by == "company_name":
            sort_col = Company.name
        elif sort_by == "email":
            sort_col = HrContact.email
        elif sort_by == "role_title":
            sort_col = HrContact.role_title
        elif sort_by == "verification_status":
            sort_col = HrContact.verification_status
        elif sort_by == "mail_status":
            sort_col = func.coalesce(EmailSendLog.status, "PENDING")
        elif sort_by == "retention_score":
            sort_col = Company.retention_score
        else:
            sort_col = HrContact.discovered_at

        if sort_order.lower() == "asc":
            data_stmt = data_stmt.order_by(sort_col.asc())
        else:
            data_stmt = data_stmt.order_by(sort_col.desc())

        offset = max(0, (page - 1) * page_size)
        data_stmt = data_stmt.offset(offset).limit(page_size)

        result = await session.execute(data_stmt)
        leads = list(result.scalars().all())
        return total, leads


