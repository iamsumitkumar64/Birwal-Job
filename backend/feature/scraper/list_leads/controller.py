import csv
import io
import uuid
from math import ceil
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.database.config.config import get_async_session
from infrastructure.service.events.event_bus import publish_event
from infrastructure.repository.lead_repo import LeadRepository
from infrastructure.repository.models import EmailOutbox, HrContact, SuppressedEmail, User
from infrastructure.repository.suppression_repo import SuppressionRepository
from infrastructure.service.security.deps import get_current_user

router = APIRouter()


@router.get("/leads")
async def list_leads_endpoint(
    q: Optional[str] = Query(default=None),
    city: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default="ALL"),
    verification_status: Optional[str] = Query(default="ALL"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    sort_by: str = Query(default="discovered_at"),
    sort_order: str = Query(default="desc"),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    total, leads = await LeadRepository.search_leads(
        session=session,
        q=q,
        city=city,
        status=status,
        verification_status=verification_status,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
        user_id=current_user.id,
    )
    contact_ids = [l.id for l in leads]
    emails_lower = [l.email.lower() for l in leads]

    outbox_by_contact: dict[uuid.UUID, EmailOutbox] = {}
    if contact_ids:
        ob_rows = (
            await session.execute(
                select(EmailOutbox)
                .where(EmailOutbox.contact_id.in_(contact_ids))
                .order_by(EmailOutbox.created_at.desc())
            )
        ).scalars().all()
        for ob in ob_rows:
            outbox_by_contact.setdefault(ob.contact_id, ob)

    suppression_by_email: dict[str, str] = {}
    if emails_lower:
        sup_rows = (
            await session.execute(
                select(SuppressedEmail).where(SuppressedEmail.email_or_domain.in_(emails_lower))
            )
        ).scalars().all()
        for s_row in sup_rows:
            suppression_by_email[s_row.email_or_domain.lower()] = s_row.reason

    def _build_item(l: HrContact) -> dict:
        ob = outbox_by_contact.get(l.id)
        sup_reason = suppression_by_email.get(l.email.lower())
        v_status = getattr(l, "verification_status", "EXTRACTED_MX_ONLY")

        mail_status = l.send_log.status if l.send_log else "PENDING"
        if not l.send_log and ob is not None:
            if ob.status in ("PENDING", "LOCKED"):
                mail_status = "QUEUED"
            elif ob.status in ("DEAD", "CANCELLED") and ob.last_error:
                mail_status = "FAILED"

        status_reason = (
            sup_reason
            or (l.send_log.error_message if l.send_log and l.send_log.error_message else None)
            or (ob.last_error if ob and ob.last_error else None)
        )
        if not status_reason and v_status == "BLOCKED":
            status_reason = "Blocked by user or suppression rule"

        return {
            "id": str(l.id),
            "company_name": l.company.name if l.company else "Unknown",
            "company_domain": l.company.domain if l.company else "",
            "city": l.company.city if l.company else None,
            "email": l.email,
            "verification_status": v_status,
            "confidence_score": getattr(l, "confidence_score", 75),
            "role_title": l.role_title,
            "source_url": l.source_url,
            "mail_status": mail_status,
            "mail_sent_at": l.send_log.sent_at if l.send_log else None,
            "status_reason": status_reason,
        }

    items = [_build_item(l) for l in leads]
    return {"total": total, "page": page, "page_size": page_size, "total_pages": ceil(total / page_size) if total > 0 else 1, "leads": items}


@router.post("/leads/{lead_id}/suppress")
async def suppress_lead_endpoint(
    lead_id: uuid.UUID,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    lead = (await session.execute(select(HrContact).where(HrContact.id == lead_id))).scalar_one_or_none()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    lead.is_verified = False
    lead.verification_status = "BLOCKED"
    await SuppressionRepository.add_suppression(session, lead.email, reason="Suppressed by user", source="manual")
    await session.commit()
    await publish_event(
        session,
        current_user.id,
        "leads:suppressed",
        {"contact_id": str(lead.id), "email": lead.email},
    )
    return {"suppressed": lead.email}


@router.get("/leads/export")
async def export_leads_csv_endpoint(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    leads = await LeadRepository.get_verified_leads(session, limit=10000)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Company", "Domain", "City", "HR Email", "Verification", "Confidence", "Role", "Source URL", "Status"])
    for l in leads:
        writer.writerow([
            l.company.name if l.company else "", l.company.domain if l.company else "", l.company.city if l.company else "",
            l.email, getattr(l, "verification_status", "EXTRACTED_MX_ONLY"), getattr(l, "confidence_score", 75),
            l.role_title, l.source_url or "", l.send_log.status if l.send_log else "PENDING",
        ])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=verified_hr_leads.csv"})
