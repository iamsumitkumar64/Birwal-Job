from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from infrastructure.database.config.config import get_async_session
from infrastructure.repository.models import Company, EmailSendLog, HrContact, User, VisitedUrl
from infrastructure.repository.outreach_repo import OutreachRepository
from infrastructure.service.security.deps import get_current_user
from feature.analytics.get_stats.dto import GetStatsResponse

router = APIRouter()

@router.get("/stats", response_model=GetStatsResponse)
async def get_stats_endpoint(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    user_id = current_user.id if current_user else None

    leads_query = select(func.count(HrContact.id))
    if user_id:
        leads_query = leads_query.where((HrContact.user_id == user_id) | (HrContact.user_id.is_(None)))
    leads_count = (await session.execute(leads_query)).scalar() or 0

    urls_count = (await session.execute(select(func.count(VisitedUrl.id)))).scalar() or 0
    companies_count = (await session.execute(select(func.count(Company.id)))).scalar() or 0

    sent_query = select(func.count(EmailSendLog.id)).where(EmailSendLog.status == "SENT")
    if user_id:
        sent_query = sent_query.where(EmailSendLog.user_id == user_id)
    sent_total = (await session.execute(sent_query)).scalar() or 0

    sent_today = await OutreachRepository.get_daily_sent_count(session, user_id=user_id)

    return GetStatsResponse(
        total_verified_leads=leads_count,
        total_visited_urls=urls_count,
        total_companies=companies_count,
        total_emails_sent=sent_total,
        emails_sent_today=sent_today,
    )

