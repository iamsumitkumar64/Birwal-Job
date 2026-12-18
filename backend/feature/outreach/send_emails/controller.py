from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from infrastructure.database.config.config import get_async_session
from infrastructure.service.events.event_bus import publish_event
from infrastructure.repository.models import User
from infrastructure.repository.outbox_repo import OutboxRepository
from infrastructure.service.security.deps import get_current_user
from feature.outreach.send_emails.dto import (
    OutreachCancelResponse,
    OutreachStatusResponse,
    SendEmailsRequest,
    SendEmailsResponse,
)
from feature.outreach.send_emails.handler import SendEmailsHandler

router = APIRouter()

@router.post("/send", response_model=SendEmailsResponse, status_code=status.HTTP_202_ACCEPTED)
async def send_emails_endpoint(
    request: SendEmailsRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    user_id = current_user.id if current_user else None
    try:
        return await SendEmailsHandler.enqueue(session, request, user_id=user_id)
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))

@router.get("/status", response_model=OutreachStatusResponse)
async def outreach_status_endpoint(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    user_id = current_user.id if current_user else None
    daily_limit = current_user.daily_limit if (current_user and current_user.daily_limit is not None) else 250
    data = await OutboxRepository.get_user_outbox_status(session, user_id=user_id, daily_limit=daily_limit)
    return OutreachStatusResponse(**data)

@router.post("/cancel", response_model=OutreachCancelResponse)
async def cancel_outreach_endpoint(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    user_id = current_user.id if current_user else None
    cancelled = await OutboxRepository.cancel_user_outbox(session, user_id=user_id)
    await publish_event(session, current_user.id, "outreach:cancelled", {"cancelled_count": cancelled})
    return OutreachCancelResponse(
        cancelled_count=cancelled,
        message=f"Cancelled {cancelled} pending queued email(s).",
    )

