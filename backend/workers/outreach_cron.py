import argparse
import asyncio
import logging
import math
import os
import random
import socket
import uuid
from datetime import datetime, timedelta, timezone

from jinja2.sandbox import SandboxedEnvironment
from rich.console import Console
from sqlalchemy import select, update

from feature.outreach.send_emails.handler import SendEmailsHandler
from feature.scraper.export_excel.handler import ExportExcelHandler
from infrastructure.service.crawler_client.email_extractor import EmailExtractor
from infrastructure.database.config.config import AsyncSessionLocal, settings
from infrastructure.database.init_db import init_db_async
from infrastructure.service.email_client.formatter import ensure_html_formatted
from infrastructure.service.email_client.smtp_client import EmailClient
from infrastructure.service.events.event_bus import publish_event
from infrastructure.repository.models import EmailTemplate, OutreachInbox, User
from infrastructure.repository.outbox_repo import OutboxRepository
from infrastructure.repository.outreach_repo import OutreachRepository
from infrastructure.repository.suppression_repo import SuppressionRepository
from infrastructure.service.security.crypto import decrypt_secret

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("outreach_cron")
console = Console()

CRON_INTERVAL_SECONDS = int(os.getenv("OUTREACH_CRON_INTERVAL_SECONDS", "120"))
MAX_BATCH_PER_USER_PER_TICK = int(os.getenv("OUTREACH_MAX_BATCH_PER_USER", "2"))
MAX_CONCURRENT_USERS = int(os.getenv("OUTREACH_MAX_CONCURRENT_USERS", "5"))
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"


async def _process_user_batch(user_id: uuid.UUID | None, semaphore: asyncio.Semaphore) -> tuple[int, int]:
    """Claim and dispatch a fair, bounded batch of outbox emails for a single user."""
    sent_count = 0
    failed_count = 0

    async with semaphore:
        async with AsyncSessionLocal() as session:
            active_user = None
            if user_id:
                active_user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()

            now = datetime.now(timezone.utc)
            if active_user and active_user.cooldown_until:
                if active_user.cooldown_until > now:
                    logger.warning(f"Circuit breaker active for user {user_id} until {active_user.cooldown_until}; skipping tick.")
                    return 0, 0
                active_user.consecutive_failures = 0
                active_user.cooldown_until = None
                active_user.circuit_breaker_reason = None
                await session.commit()
                logger.info(f"Circuit breaker cooldown expired for user {user_id}; reset consecutive_failures to 0.")

            daily_limit = active_user.daily_limit if (active_user and active_user.daily_limit) else 250
            min_delay = max(35, active_user.min_delay_seconds if active_user and active_user.min_delay_seconds else 35)
            max_delay = max(min_delay, active_user.max_delay_seconds if active_user and active_user.max_delay_seconds else 75)

            daily_sent = await OutreachRepository.get_daily_sent_count(session, user_id=user_id)
            remaining_daily = max(0, daily_limit - daily_sent)
            if remaining_daily <= 0:
                logger.info(f"User {user_id} reached daily limit ({daily_limit}); skipping tick.")
                return 0, 0

            # Server-restart safe: honor latest sent_at timestamp in PostgreSQL
            last_sent_at = await OutreachRepository.get_last_sent_at(session, user_id=user_id)
            if last_sent_at:
                elapsed = (now - last_sent_at).total_seconds()
                target_gap = random.randint(min_delay, max_delay)
                if elapsed < target_gap:
                    wait_sec = target_gap - elapsed
                    if wait_sec > CRON_INTERVAL_SECONDS:
                        logger.info(f"Cooldown active ({wait_sec:.0f}s remaining) for user={user_id}; deferring tick.")
                        return 0, 0
                    logger.info(f"Restart-safe cooldown: waiting {wait_sec:.1f}s before sending for user={user_id}.")
                    await asyncio.sleep(wait_sec)

            avg_delay = max(1, (min_delay + max_delay) / 2)
            window_capacity = max(1, math.floor(CRON_INTERVAL_SECONDS / avg_delay))
            batch_size = min(remaining_daily, window_capacity, MAX_BATCH_PER_USER_PER_TICK)

            latest_inbox = (
                await session.execute(
                    select(OutreachInbox)
                    .where(OutreachInbox.user_id == user_id if user_id else OutreachInbox.user_id.is_(None))
                    .order_by(OutreachInbox.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            newest_first = (latest_inbox.payload or {}).get("send_order", "newest") != "oldest" if latest_inbox else True

            items = await OutboxRepository.claim_user_batch(
                session=session,
                user_id=user_id,
                batch_size=batch_size,
                worker_id=WORKER_ID,
                lease_seconds=max(CRON_INTERVAL_SECONDS + 120, 720),
                newest_first=newest_first,
            )
            if not items:
                return 0, 0

            logger.info(f"Claimed {len(items)} outbox email(s) for user={user_id} (batch_size={batch_size}).")

            processed_ids: set[uuid.UUID] = set()
            try:
              for idx, item in enumerate(items):
                payload = item.inbox.payload if item.inbox and item.inbox.payload else {}
                item_min_delay = max(35, int(payload.get("min_delay_seconds") or min_delay))
                item_max_delay = max(item_min_delay, int(payload.get("max_delay_seconds") or max_delay))

                # Always enforce live DB daily_limit so updating users.daily_limit applies to queued batches
                current_daily = await OutreachRepository.get_daily_sent_count(session, user_id=user_id)
                if current_daily >= daily_limit:
                    logger.info(f"User {user_id} hit daily limit ({daily_limit}).")
                    break
                processed_ids.add(item.id)

                sender_email = ((active_user.smtp_email if active_user else None) or payload.get("sender_email") or settings.MAIL_USERNAME or "").strip()
                sender_password = (
                    (decrypt_secret(active_user.smtp_password) if (active_user and active_user.smtp_password) else None)
                    or decrypt_secret(payload.get("sender_password_enc", ""))
                    or settings.MAIL_PASSWORD
                    or ""
                ).strip()

                if not settings.USE_MAILPIT and (not sender_email or not sender_password or sender_password == "your_app_password_here"):
                    cred_err = "SMTP credentials missing. Please add your Gmail address and App Password in Settings."
                    await OutboxRepository.mark_outbox_retry_or_dead(
                        session=session,
                        outbox_id=item.id,
                        contact_id=item.contact_id,
                        user_id=user_id,
                        recipient_email=item.recipient_email,
                        subject_line="Outreach paused",
                        resume_file_name="resume.pdf",
                        error_message=cred_err,
                        force_dead=True,
                    )
                    await publish_event(
                        session,
                        user_id,
                        "outreach:failed",
                        {"contact_id": str(item.contact_id), "email": item.recipient_email, "mail_status": "FAILED", "error": cred_err},
                    )
                    logger.warning(f"Stopping outreach tick for user={user_id}: {cred_err}")
                    break
                sender_name = payload.get("sender_name") or (active_user.full_name if active_user else None) or settings.SENDER_NAME
                smtp_server = payload.get("smtp_server") or (active_user.smtp_host if active_user else None) or settings.MAIL_SERVER
                smtp_port = int(payload.get("smtp_port") or (active_user.smtp_port if active_user else None) or settings.MAIL_PORT)

                # Resolve resume path
                resume_to_send = None
                resume_display_name = "resume.pdf"
                if active_user and active_user.resume_path:
                    candidate = os.path.abspath(active_user.resume_path)
                    if os.path.exists(candidate):
                        resume_to_send = candidate
                        resume_display_name = active_user.resume_filename or os.path.basename(candidate)
                if not resume_to_send:
                    fallback_path = os.path.abspath(payload.get("resume_path") or settings.RESUME_PATH)
                    if os.path.exists(fallback_path):
                        resume_to_send = fallback_path
                        resume_display_name = os.path.basename(fallback_path)

                # Resolve template
                active_subject_template = payload.get("custom_subject")
                active_template_html = payload.get("custom_body_html")
                template_id = payload.get("template_id")
                if not active_template_html and template_id:
                    try:
                        tpl = (
                            await session.execute(select(EmailTemplate).where(EmailTemplate.id == uuid.UUID(str(template_id))))
                        ).scalar_one_or_none()
                        if tpl:
                            active_subject_template = active_subject_template or tpl.subject_template
                            active_template_html = tpl.body_html
                    except ValueError:
                        pass
                if not active_template_html and user_id:
                    tpl = (
                        await session.execute(
                            select(EmailTemplate).where(EmailTemplate.user_id == user_id, EmailTemplate.is_default == True)
                        )
                    ).scalar_one_or_none()
                    if tpl:
                        active_subject_template = active_subject_template or tpl.subject_template
                        active_template_html = tpl.body_html

                lead = item.contact
                company_name = lead.company.name if (lead and lead.company) else "your company"
                hr_name = (lead.full_name if lead else None) or "Hiring Team"
                city = lead.company.city if (lead and lead.company and lead.company.city) else "India"
                role_title = SendEmailsHandler.resolve_target_role(
                    lead.role_title if lead else None,
                    payload.get("target_role"),
                )

                context = {
                    "hr_name": hr_name,
                    "company_name": company_name,
                    "role_title": role_title,
                    "city": city,
                    "sender_name": sender_name,
                    "sender_phone": payload.get("sender_phone") or settings.SENDER_PHONE,
                    "sender_portfolio": payload.get("sender_portfolio") or settings.SENDER_PORTFOLIO,
                    "sender_linkedin": payload.get("sender_linkedin") or settings.SENDER_LINKEDIN,
                    "sender_github": payload.get("sender_github") or settings.SENDER_GITHUB,
                    "sender_email": sender_email or "",
                }

                if active_subject_template:
                    try:
                        subject = SandboxedEnvironment(autoescape=True).from_string(active_subject_template).render(**context)
                    except Exception:
                        subject = f"Application for {role_title} — {sender_name}"
                else:
                    subject = f"Application for Full Stack Developer — {sender_name}"

                if active_template_html:
                    try:
                        raw_html = SandboxedEnvironment(autoescape=True).from_string(active_template_html).render(**context)
                        html_content = ensure_html_formatted(raw_html)
                    except Exception:
                        html_content = SendEmailsHandler._render_template(**{
                            "hr_name": hr_name,
                            "company_name": company_name,
                            "role_title": role_title,
                            "city": city,
                            "sender_name": sender_name,
                            "sender_phone": context["sender_phone"],
                            "sender_portfolio": context["sender_portfolio"],
                            "sender_linkedin": context["sender_linkedin"],
                            "sender_github": context["sender_github"],
                        })
                else:
                    html_content = SendEmailsHandler._render_template(
                        hr_name=hr_name,
                        company_name=company_name,
                        role_title=role_title,
                        city=city,
                        sender_name=sender_name,
                        sender_phone=context["sender_phone"],
                        sender_portfolio=context["sender_portfolio"],
                        sender_linkedin=context["sender_linkedin"],
                        sender_github=context["sender_github"],
                    )

                # Blacklist + pre-send deliverability check (typo, MX, optional SMTP RCPT TO)
                suppressed, sup_reason = await SuppressionRepository.is_suppressed(session, item.recipient_email)
                is_valid, reason, v_status = await EmailExtractor.validate_email_deliverability(item.recipient_email, check_smtp=True)
                if suppressed or not is_valid:
                    failed_count += 1
                    err_msg = f"Skipped (pre-send check): {sup_reason or reason}"
                    logger.warning(f"{item.recipient_email}: {err_msg}")
                    if not suppressed and v_status in {"INVALID_MAILBOX", "BLOCKED"}:
                        await SuppressionRepository.add_suppression(session, item.recipient_email, reason=err_msg, source="pre_send")
                    await OutboxRepository.mark_outbox_retry_or_dead(
                        session=session,
                        outbox_id=item.id,
                        contact_id=item.contact_id,
                        user_id=user_id,
                        recipient_email=item.recipient_email,
                        subject_line=subject,
                        resume_file_name=resume_display_name,
                        error_message=err_msg,
                        force_dead=True,
                    )
                    await publish_event(
                        session,
                        user_id,
                        "outreach:failed",
                        {
                            "contact_id": str(item.contact_id),
                            "email": item.recipient_email,
                            "mail_status": "FAILED",
                            "error": err_msg,
                            "is_dead": True,
                        },
                    )
                    ExportExcelHandler.update_lead_email_status(
                        file_path="exports/leads_master.xlsx",
                        email=item.recipient_email,
                        status="FAILED",
                    )
                    continue

                try:
                    await publish_event(
                        session,
                        user_id,
                        "outreach:in_progress",
                        {"contact_id": str(item.contact_id), "email": item.recipient_email, "mail_status": "IN_PROGRESS"},
                    )
                    email_client = EmailClient(
                        mail_username=sender_email,
                        mail_password=sender_password,
                        mail_from=sender_email,
                        mail_from_name=sender_name,
                        mail_server=smtp_server,
                        mail_port=smtp_port,
                    )
                    await email_client.send_email(
                        recipient_email=item.recipient_email,
                        subject=subject,
                        body_html=html_content,
                        resume_attachment_path=resume_to_send,
                    )
                    await OutboxRepository.mark_outbox_sent(
                        session=session,
                        outbox_id=item.id,
                        contact_id=item.contact_id,
                        user_id=user_id,
                        recipient_email=item.recipient_email,
                        subject_line=subject,
                        resume_file_name=resume_display_name,
                    )
                    sent_now = datetime.now(timezone.utc)
                    ExportExcelHandler.update_lead_email_status(
                        file_path="exports/leads_master.xlsx",
                        email=item.recipient_email,
                        status="YES",
                        sent_at=sent_now,
                    )
                    sent_count += 1
                    await publish_event(
                        session,
                        user_id,
                        "outreach:sent",
                        {
                            "contact_id": str(item.contact_id),
                            "email": item.recipient_email,
                            "mail_status": "SENT",
                            "sent_at": sent_now.isoformat(),
                        },
                    )
                    if active_user and active_user.consecutive_failures > 0:
                        active_user.consecutive_failures = 0
                        active_user.cooldown_until = None
                        active_user.circuit_breaker_reason = None
                        await session.commit()
                    logger.info(f"✔ Delivered to {item.recipient_email} ({company_name})")
                except Exception as exc:
                    failed_count += 1
                    err_txt = str(exc)
                    err_lower = err_txt.lower()
                    is_cred_error = any(
                        tok in err_lower
                        for tok in (
                            "credentials",
                            "authentication",
                            "username and password",
                            "535",
                            "534",
                            "530",
                            "unexpected eof",
                            "connection unexpectedly closed",
                            "smtp authentication failed",
                        )
                    )
                    if is_cred_error:
                        processed_ids.discard(item.id)
                        logger.error(f"Credential/SMTP auth error for user={user_id}; pausing queue without burning lead: {err_txt}")
                        if active_user:
                            active_user.cooldown_until = datetime.now(timezone.utc) + timedelta(minutes=15)
                            active_user.circuit_breaker_reason = (
                                "SMTP authentication failed — update your 16-character Gmail App Password in Profile & Setup"
                            )
                            await session.commit()
                            await publish_event(
                                session,
                                user_id,
                                "outreach:circuit_breaker",
                                {
                                    "cooldown_until": active_user.cooldown_until.isoformat(),
                                    "circuit_breaker_reason": active_user.circuit_breaker_reason,
                                },
                            )
                        break
                    if "550" in err_txt or "5.1.1" in err_txt or "User unknown" in err_txt:
                        await SuppressionRepository.add_suppression(session, item.recipient_email, reason=err_txt, source="smtp_bounce")
                    outcome = await OutboxRepository.mark_outbox_retry_or_dead(
                        session=session,
                        outbox_id=item.id,
                        contact_id=item.contact_id,
                        user_id=user_id,
                        recipient_email=item.recipient_email,
                        subject_line=subject,
                        resume_file_name=resume_display_name,
                        error_message=err_txt,
                        force_dead=False,
                    )
                    logger.error(f"✘ Failed sending to {item.recipient_email} (status={outcome}): {exc}")
                    if outcome == "DEAD":
                        ExportExcelHandler.update_lead_email_status(
                            file_path="exports/leads_master.xlsx",
                            email=item.recipient_email,
                            status="FAILED",
                        )
                    await publish_event(
                        session,
                        user_id,
                        "outreach:failed",
                        {
                            "contact_id": str(item.contact_id),
                            "email": item.recipient_email,
                            "mail_status": "FAILED" if outcome == "DEAD" else "PENDING",
                            "error": err_txt,
                            "is_dead": outcome == "DEAD",
                        },
                    )
                    if active_user:
                        active_user.consecutive_failures += 1
                        if active_user.consecutive_failures >= 3:
                            active_user.cooldown_until = datetime.now(timezone.utc) + timedelta(minutes=15)
                            active_user.circuit_breaker_reason = "3 consecutive send/bounce failures; paused 15 minutes"
                            await session.commit()
                            await publish_event(
                                session,
                                user_id,
                                "outreach:circuit_breaker",
                                {
                                    "cooldown_until": active_user.cooldown_until.isoformat(),
                                    "circuit_breaker_reason": active_user.circuit_breaker_reason,
                                },
                            )
                            logger.error(f"Circuit breaker tripped for user={user_id}: {active_user.circuit_breaker_reason}")
                            break
                        await session.commit()

                if idx < len(items) - 1:
                    delay = random.randint(item_min_delay, max(item_min_delay, item_max_delay))
                    logger.info(f"Throttling {delay}s before next email for user={user_id}...")
                    await asyncio.sleep(delay)
            finally:
                unprocessed_ids = [it.id for it in items if it.id not in processed_ids]
                if unprocessed_ids:
                    released = await OutboxRepository.release_locked_items(session, unprocessed_ids)
                    if released:
                        logger.info(f"Released {released} unprocessed locked outbox item(s) for user={user_id}.")

    return sent_count, failed_count


async def _record_cron_state(
    status: str,
    last_started_at: datetime | None = None,
    last_finished_at: datetime | None = None,
    next_run_at: datetime | None = None,
    last_sent_count: int | None = None,
    last_failed_count: int | None = None,
    active_users_count: int | None = None,
) -> None:
    try:
        async with AsyncSessionLocal() as session:
            cron_data = await OutboxRepository.upsert_worker_heartbeat(
                session=session,
                worker_name="outreach_cron",
                worker_id=WORKER_ID,
                status=status,
                interval_seconds=CRON_INTERVAL_SECONDS,
                max_batch_per_tick=MAX_BATCH_PER_USER_PER_TICK,
                last_started_at=last_started_at,
                last_finished_at=last_finished_at,
                next_run_at=next_run_at,
                last_sent_count=last_sent_count,
                last_failed_count=last_failed_count,
                active_users_count=active_users_count,
            )
            await publish_event(session, None, "cron:status", cron_data)
    except Exception as exc:
        logger.warning(f"Failed to record cron heartbeat ({status}): {exc}")


async def run_tick() -> tuple[int, int]:
    """Execute one cron tick: reclaim leases, expand inbox, dispatch fair batches."""
    started_at = datetime.now(timezone.utc)
    await _record_cron_state(status="RUNNING", last_started_at=started_at)

    total_sent = 0
    total_failed = 0
    active_users = 0
    try:
        async with AsyncSessionLocal() as session:
            reclaimed = await OutboxRepository.reclaim_expired_leases(session)
            if reclaimed:
                logger.info(f"Reclaimed {reclaimed} expired outbox lease(s).")
                await publish_event(session, None, "outreach:expanded", {"reclaimed_count": reclaimed})

            inbox_events = await OutboxRepository.claim_pending_inbox_events(session, limit=20)
            for event in inbox_events:
                event_id = event.id
                event_user_id = event.user_id
                try:
                    expanded = await OutboxRepository.expand_inbox_to_outbox(session, event)
                    logger.info(f"Expanded inbox event {event_id} -> {expanded} outbox task(s).")
                    await publish_event(session, event_user_id, "outreach:expanded", {"expanded_count": expanded})
                except Exception as exc:
                    await session.rollback()
                    await session.execute(
                        update(OutreachInbox)
                        .where(OutreachInbox.id == event_id)
                        .values(status="FAILED", error_message=str(exc))
                    )
                    await session.commit()
                    logger.error(f"Failed expanding inbox event {event_id}: {exc}")

            user_ids = await OutboxRepository.get_active_outbox_user_ids(session)

        active_users = len(user_ids)
        if not user_ids:
            logger.info("No pending outbox tasks to process.")
            return 0, 0

        semaphore = asyncio.Semaphore(MAX_CONCURRENT_USERS)
        results = await asyncio.gather(*(_process_user_batch(uid, semaphore) for uid in user_ids))
        total_sent = sum(r[0] for r in results)
        total_failed = sum(r[1] for r in results)
        logger.info(f"Tick complete: sent={total_sent}, failed/retried={total_failed}, active_users={active_users}")
        return total_sent, total_failed
    finally:
        finished_at = datetime.now(timezone.utc)
        next_run_at = finished_at + timedelta(seconds=CRON_INTERVAL_SECONDS)
        await _record_cron_state(
            status="IDLE",
            last_finished_at=finished_at,
            next_run_at=next_run_at,
            last_sent_count=total_sent,
            last_failed_count=total_failed,
            active_users_count=active_users,
        )


async def main(run_once: bool = False) -> None:
    await init_db_async()
    logger.info(f"Outreach cron worker started (id={WORKER_ID}, interval={CRON_INTERVAL_SECONDS}s, max_batch={MAX_BATCH_PER_USER_PER_TICK}).")
    while True:
        try:
            await run_tick()
        except Exception as exc:
            logger.exception(f"Unexpected error in outreach cron tick: {exc}")
        if run_once:
            break
        await asyncio.sleep(CRON_INTERVAL_SECONDS)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Outreach 10-minute cron worker")
    parser.add_argument("--once", action="store_true", help="Run a single tick and exit")
    args = parser.parse_args()
    asyncio.run(main(run_once=args.once))

