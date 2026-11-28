from fastapi import APIRouter
from feature.outreach.send_emails.controller import router as send_emails_router
from feature.outreach.preview_email.controller import router as preview_email_router
from feature.outreach.sync_bounces.controller import router as sync_bounces_router

outreach_router = APIRouter(prefix="/outreach", tags=["Email Outreach"])
outreach_router.include_router(send_emails_router)
outreach_router.include_router(preview_email_router)
outreach_router.include_router(sync_bounces_router)
