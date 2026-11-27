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
from infrastructure.repository.lead_repo import LeadRepository
from infrastructure.repository.models import HrContact, User
from infrastructure.repository.suppression_repo import SuppressionRepository
from infrastructure.security.deps import get_current_user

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
    items = [
        {
            "id": str(l.id),
            "company_name": l.company.name if l.company else "Unknown",
            "company_domain": l.company.domain if l.company else "",
            "city": l.company.city if l.company else None,
            "email": l.email,
            "verification_status": getattr(l, "verification_status", "EXTRACTED_MX_ONLY"),
            "confidence_score": getattr(l, "confidence_score", 75),
            "role_title": l.role_title,
            "source_url": l.source_url,
            "mail_status": l.send_log.status if l.send_log else "PENDING",
            "mail_sent_at": l.send_log.sent_at if l.send_log else None,
        }
        for l in leads
    ]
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
