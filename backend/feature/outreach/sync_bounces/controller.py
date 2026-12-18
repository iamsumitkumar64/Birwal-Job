import asyncio
import email
import imaplib
import logging
import re
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feature.scraper.export_excel.handler import ExportExcelHandler
from infrastructure.database.config.config import get_async_session
from infrastructure.service.events.event_bus import publish_event
from infrastructure.repository.models import EmailSendLog, HrContact, User
from infrastructure.repository.suppression_repo import SuppressionRepository
from infrastructure.service.security.crypto import decrypt_secret
from infrastructure.service.security.deps import get_current_user

logger = logging.getLogger("sync_bounces")
router = APIRouter()

DSN_RECIPIENT_REGEX = re.compile(
    r"(?:Final-Recipient|Original-Recipient|X-Failed-Recipients)\s*:\s*(?:rfc822\s*;\s*)?([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)",
    re.IGNORECASE,
)


def parse_bounced_recipients_from_dsn(raw_bytes: bytes) -> list[str]:
    msg = email.message_from_bytes(raw_bytes)
    found: set[str] = set()
    val = msg.get("X-Failed-Recipients")
    if val:
        for addr in re.findall(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", val):
            found.add(addr.lower())
    for part in msg.walk():
        if part.get_content_type() in {"message/delivery-status", "text/plain", "text/rfc822-headers"}:
            payload = part.get_payload(decode=True)
            text = payload.decode("utf-8", errors="ignore") if isinstance(payload, bytes) else str(part.get_payload())
            for match in DSN_RECIPIENT_REGEX.findall(text):
                found.add(match.lower())
    return sorted(found)


def _fetch_gmail_dsn_sync(imap_email: str, app_password: str, limit: int = 50) -> list[str]:
    bounced: set[str] = set()
    with imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=15) as mail:
        mail.login(imap_email, app_password)
        status_sel, _ = mail.select("INBOX", readonly=True)
        if status_sel != "OK":
            raise imaplib.IMAP4.error("Could not select INBOX")

        msg_ids: list[bytes] = []
        seen_ids: set[bytes] = set()
        for sender in ("mailer-daemon", "postmaster"):
            st, data = mail.search(None, "FROM", f'"{sender}"')
            if st == "OK" and data and data[0]:
                for mid in data[0].split()[-limit:]:
                    if mid not in seen_ids:
                        seen_ids.add(mid)
                        msg_ids.append(mid)

        for mid in msg_ids[-limit:]:
            st_fetch, msg_data = mail.fetch(mid, "(RFC822)")
            if st_fetch != "OK" or not msg_data:
                continue
            for item in msg_data:
                if isinstance(item, tuple) and isinstance(item[1], bytes):
                    bounced.update(parse_bounced_recipients_from_dsn(item[1]))
    return sorted(bounced)


@router.post("/sync-bounces")
async def sync_bounces_endpoint(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    if not current_user.smtp_email or not current_user.smtp_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Configure Gmail & App Password in Settings first.")
    app_pwd = decrypt_secret(current_user.smtp_password)
    try:
        bounced_emails = await asyncio.to_thread(_fetch_gmail_dsn_sync, current_user.smtp_email, app_pwd)
    except imaplib.IMAP4.error as exc:
        err_str = str(exc)
        logger.warning(f"IMAP error during bounce sync for {current_user.smtp_email}: {err_str}")
        lower = err_str.lower()
        if "authenticationfailed" in lower or "invalid credentials" in lower or "application-specific password" in lower:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Gmail IMAP authentication failed. Verify your Gmail address & App Password in Settings and ensure IMAP access is enabled in Gmail.",
            )
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"IMAP bounce sync failed: {err_str}")
    except Exception as exc:
        logger.exception(f"Unexpected error during bounce sync for {current_user.smtp_email}: {exc}")
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"IMAP bounce sync failed: {exc}")

    updated = 0
    for addr in bounced_emails:
        logs = list((await session.execute(select(EmailSendLog).where(EmailSendLog.recipient_email == addr))).scalars().all())
        for log in logs:
            log.status = "BOUNCED"
            log.error_message = "Bounced via Gmail mailer-daemon/postmaster DSN"
            updated += 1
        contact = (await session.execute(select(HrContact).where(HrContact.email == addr))).scalar_one_or_none()
        if contact:
            contact.is_verified = False
            contact.verification_status = "BOUNCED"
        await SuppressionRepository.add_suppression(session, addr, reason="Gmail DSN bounce", source="imap_bounce")
        ExportExcelHandler.update_lead_email_status("exports/leads_master.xlsx", addr, "BOUNCED")

    await session.commit()
    if bounced_emails or updated > 0:
        await publish_event(
            session,
            current_user.id,
            "outreach:bounces_synced",
            {"bounced_count": len(bounced_emails), "updated_send_logs": updated, "emails": bounced_emails},
        )
    return {"bounced_addresses_found": len(bounced_emails), "bounced_emails": bounced_emails, "updated_send_logs": updated}
