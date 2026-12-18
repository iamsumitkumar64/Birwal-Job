from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from feature.scraper.find_leads.dto import FindLeadsRequest, FindLeadsResponse
from feature.scraper.find_leads.handler import CrawlerState
from infrastructure.database.config.config import get_async_session
from infrastructure.service.events.event_bus import publish_event
from infrastructure.repository.crawler_repo import CrawlerRepository
from infrastructure.repository.lead_repo import LeadRepository
from infrastructure.repository.models import User
from infrastructure.service.security.deps import get_current_user

router = APIRouter()


@router.get("/status")
async def get_crawler_status_endpoint(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    active_job = await CrawlerRepository.get_active_job(session)
    if active_job:
        return {
            "is_running": True,
            "status": active_job.status,
            "job_id": str(active_job.id),
            "started_at": active_job.started_at.isoformat() if active_job.started_at else None,
        }
    latest = await CrawlerRepository.get_latest_job(session)
    return {
        "is_running": False,
        "job_id": str(latest.id) if latest else None,
        "last_status": latest.status if latest else "IDLE",
        "scraped_leads": latest.scraped_leads if latest else 0,
    }


@router.post("/find-leads", response_model=FindLeadsResponse, status_code=status.HTTP_202_ACCEPTED)
async def find_leads_endpoint(
    request: FindLeadsRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    if await CrawlerRepository.get_active_job(session):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A crawler is already active.")
    current_user.discovery_roles = ", ".join(r.strip() for r in request.roles if r.strip()) or None
    current_user.discovery_cities = ", ".join(c.strip() for c in request.cities if c.strip()) or None
    current_user.discovery_target_leads = request.target_leads
    session.add(current_user)
    job = await CrawlerRepository.create_job(
        session=session,
        user_id=current_user.id,
        roles=request.roles,
        cities=request.cities,
        target_leads=request.target_leads,
        days_old=request.days_old,
        export_excel_after=request.export_excel_after,
        status="QUEUED",
    )
    await publish_event(session, current_user.id, "discovery:queued", {"job_id": str(job.id), "is_running": True})
    total = await LeadRepository.count_leads(session)
    return FindLeadsResponse(
        scraped_new_leads=0,
        total_verified_leads=total,
        visited_urls_count=0,
        message=f"Lead discovery crawler queued (Job ID: {job.id}).",
    )


@router.post("/cancel")
async def cancel_crawler_endpoint(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    was_running = CrawlerState.request_cancellation()
    stopped = await CrawlerRepository.cancel_all_running(session, reason="Cancelled by user")
    await publish_event(session, current_user.id, "discovery:completed", {"is_running": False, "scraped_new_leads": 0})
    return {"success": was_running or stopped > 0, "is_running": False}
