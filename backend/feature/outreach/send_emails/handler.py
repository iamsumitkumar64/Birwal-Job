import asyncio
import logging
import os
import random
import uuid
from datetime import datetime, timezone
from jinja2 import FileSystemLoader
from jinja2.sandbox import SandboxedEnvironment
from rich.console import Console
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.database.config.config import settings
from infrastructure.service.crawler_client.email_extractor import EmailExtractor
from infrastructure.service.email_client.formatter import ensure_html_formatted
from infrastructure.service.email_client.smtp_client import EmailClient
from infrastructure.service.events.event_bus import publish_event
from infrastructure.repository.models import EmailTemplate, User
from infrastructure.repository.outbox_repo import OutboxRepository
from infrastructure.repository.outreach_repo import OutreachRepository
from infrastructure.service.security.crypto import decrypt_secret, encrypt_secret
from feature.outreach.send_emails.dto import SendEmailsRequest, SendEmailsResponse
from feature.scraper.export_excel.handler import ExportExcelHandler

logger = logging.getLogger("outreach")
console = Console()

DEFAULT_TARGET_ROLE = "Full Stack Developer (Node.js / MERN)"
NON_JOB_ROLE_TITLES = {
    "hr / talent acquisition",
    "hr",
    "talent acquisition",
    "recruiter",
    "human resources",
}

class SendEmailsHandler:
    @staticmethod
    def resolve_target_role(lead_role_title: str | None, override_role: str | None = None) -> str:
        """Resolve the job role being applied for, never using generic HR/Recruiter titles."""
        if override_role and override_role.strip():
            return override_role.strip()
        if lead_role_title and lead_role_title.strip():
            if lead_role_title.strip().lower() not in NON_JOB_ROLE_TITLES:
                return lead_role_title.strip()
        return DEFAULT_TARGET_ROLE
    @staticmethod
    def _render_template(
        hr_name: str,
        company_name: str,
        role_title: str,
        city: str,
        sender_name: str | None = None,
        sender_phone: str | None = None,
        sender_portfolio: str | None = None,
        sender_linkedin: str | None = None,
        sender_github: str | None = None,
    ) -> str:
        env = Environment(loader=FileSystemLoader("assets/templates"))
        template = env.get_template("cold_outreach.html")
        return template.render(
            hr_name=hr_name,
            company_name=company_name,
            role_title=role_title,
            city=city,
            sender_name=sender_name or settings.SENDER_NAME,
            sender_phone=sender_phone or settings.SENDER_PHONE,
            sender_portfolio=sender_portfolio or settings.SENDER_PORTFOLIO,
            sender_linkedin=sender_linkedin or settings.SENDER_LINKEDIN,
            sender_github=sender_github or settings.SENDER_GITHUB,
        )

    @staticmethod
    async def enqueue(
        session: AsyncSession,
        request: SendEmailsRequest,
        user_id: uuid.UUID | None = None,
    ) -> SendEmailsResponse:
        """
        Validate credentials and persist an outreach campaign intent into outreach_inbox
        so the 10-minute cron worker can expand and dispatch it in fair batches.
        """
        active_user = None
        if user_id:
            active_user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()

        sender_email = (
            request.sender_email
            or (active_user.smtp_email if active_user else None)
            or settings.MAIL_FROM
            or settings.MAIL_USERNAME
            or ""
        ).strip()
        sender_password = (
            request.sender_password
            or (decrypt_secret(active_user.smtp_password) if (active_user and active_user.smtp_password) else None)
            or settings.MAIL_PASSWORD
            or ""
        ).strip()

        if not settings.USE_MAILPIT:
            if (
                not sender_email
                or "@" not in sender_email
                or sender_email in {"your_email@gmail.com", "you@gmail.com"}
                or not sender_password
                or sender_password == "your_app_password_here"
            ):
                raise ValueError(
                    "SMTP credentials missing. Please add your Gmail address and 16-character App Password in Settings before starting outreach."
                )
            smtp_host = (request.smtp_server or (active_user.smtp_host if active_user else None) or settings.MAIL_SERVER or "").lower()
            if "gmail" in smtp_host and len(sender_password.replace(" ", "")) != 16:
                raise ValueError(
                    "Gmail App Password must be 16 characters. Please update your App Password in Profile & Setup before starting outreach."
                )

        effective_daily_limit = (
            request.daily_limit
            if request.daily_limit is not None
            else (active_user.daily_limit if active_user and active_user.daily_limit else 250)
        )

        payload = {
            "sender_email": sender_email,
            "sender_password_enc": encrypt_secret(sender_password),
            "sender_name": request.sender_name or (active_user.full_name if active_user else None) or settings.SENDER_NAME,
            "smtp_server": request.smtp_server or (active_user.smtp_host if active_user else None) or settings.MAIL_SERVER,
            "smtp_port": request.smtp_port or (active_user.smtp_port if active_user else None) or settings.MAIL_PORT,
            "sender_phone": request.sender_phone or (active_user.phone if active_user else None) or settings.SENDER_PHONE,
            "sender_portfolio": request.sender_portfolio or (active_user.portfolio_url if active_user else None) or settings.SENDER_PORTFOLIO,
            "sender_linkedin": request.sender_linkedin or (active_user.linkedin_url if active_user else None) or settings.SENDER_LINKEDIN,
            "sender_github": request.sender_github or (active_user.github_url if active_user else None) or settings.SENDER_GITHUB,
            "template_id": request.template_id,
            "custom_subject": request.custom_subject,
            "custom_body_html": request.custom_body_html,
            "lead_ids": request.lead_ids,
            "daily_limit": effective_daily_limit,
            "min_delay_seconds": request.min_delay_seconds,
            "max_delay_seconds": request.max_delay_seconds,
            "resume_path": request.resume_path,
            "target_role": request.target_role,
            "send_order": request.send_order,
        }

        idem_key = request.idempotency_key or f"{user_id or 'anon'}:{uuid.uuid4()}"
        event = await OutboxRepository.enqueue_inbox_event(
            session=session,
            user_id=user_id,
            idempotency_key=idem_key,
            payload=payload,
        )
        await publish_event(session, user_id, "outreach:queued", {"inbox_id": str(event.id)})
        daily_sent = await OutreachRepository.get_daily_sent_count(session, user_id=user_id)

        return SendEmailsResponse(
            inbox_id=str(event.id),
            status="QUEUED",
            sent_count=0,
            failed_count=0,
            daily_total_sent=daily_sent,
            message="Outreach queued in inbox. The background cron worker will dispatch emails in safe batches.",
        )

    @staticmethod
    async def execute(
        session: AsyncSession,
        request: SendEmailsRequest,
        user_id: uuid.UUID | None = None,
    ) -> SendEmailsResponse:
        # Validate credentials for live delivery
        active_email = (request.sender_email or settings.MAIL_USERNAME or "").strip()
        active_password = (request.sender_password or settings.MAIL_PASSWORD or "").strip()

        if not settings.USE_MAILPIT:
            if not active_email or not active_password or active_password == "your_app_password_here":
                raise ValueError(
                    "SMTP credentials missing. Please provide your Sender Email and App Password in Outreach settings to dispatch emails."
                )

        email_client = EmailClient(
            mail_username=request.sender_email,
            mail_password=request.sender_password,
            mail_from=request.sender_email,
            mail_server=request.smtp_server,
            mail_port=request.smtp_port,
            mail_from_name=request.sender_name,
        )

        sent_count = 0
        failed_count = 0

        # Parse target lead IDs if provided
        target_uuids = None
        if request.lead_ids:
            target_uuids = []
            for lid in request.lead_ids:
                try:
                    target_uuids.append(uuid.UUID(str(lid)))
                except (ValueError, TypeError):
                    continue

        # Resolve user-specific resume and custom template if logged in
        resume_to_send = None
        resume_display_name = "resume.pdf"
        active_template_html = request.custom_body_html
        active_subject_template = request.custom_subject

        if user_id:
            user_stmt = select(User).where(User.id == user_id)
            user_res = await session.execute(user_stmt)
            active_user = user_res.scalar_one_or_none()
            if active_user:
                if active_user.resume_path:
                    candidate_path = os.path.abspath(active_user.resume_path)
                    if os.path.exists(candidate_path):
                        resume_to_send = candidate_path
                        resume_display_name = active_user.resume_filename or os.path.basename(candidate_path)
                        console.print(f"[bold green]Using logged-in user's custom resume:[/bold green] {resume_display_name}")

                # Populate profile links and sender defaults from database if not passed in request
                if not request.sender_name and active_user.full_name:
                    request.sender_name = active_user.full_name
                if not request.sender_portfolio and active_user.portfolio_url:
                    request.sender_portfolio = active_user.portfolio_url
                if not request.sender_github and active_user.github_url:
                    request.sender_github = active_user.github_url
                if not request.sender_linkedin and active_user.linkedin_url:
                    request.sender_linkedin = active_user.linkedin_url
                if not request.sender_phone and active_user.phone:
                    request.sender_phone = active_user.phone

            # Resolve custom template from database
            if not active_template_html:
                if request.template_id:
                    try:
                        tmpl_uuid = uuid.UUID(str(request.template_id))
                        tmpl = await session.get(EmailTemplate, tmpl_uuid)
                        if tmpl:
                            active_template_html = tmpl.body_html
                            active_subject_template = tmpl.subject_template
                            console.print(f"[bold cyan]Using custom database email template:[/bold cyan] {tmpl.name}")
                    except Exception as te:
                        logger.warning(f"Failed loading requested template {request.template_id}: {te}")

                if not active_template_html and user_id:
                    tmpl_stmt = select(EmailTemplate).where(
                        EmailTemplate.user_id == user_id, EmailTemplate.is_default == True
                    )
                    tmpl_res = await session.execute(tmpl_stmt)
                    default_tmpl = tmpl_res.scalar_one_or_none()
                    if default_tmpl:
                        active_template_html = default_tmpl.body_html
                        active_subject_template = default_tmpl.subject_template
                        console.print(f"[bold cyan]Using user's default database email template:[/bold cyan] {default_tmpl.name}")

        # Fallback to requested or default resume if user hasn't uploaded one
        if not resume_to_send:
            resume_abs_path = os.path.abspath(request.resume_path)
            if not os.path.exists(resume_abs_path):
                console.print(f"[bold red]Warning:[/bold red] Resume not found at {resume_abs_path}. Sending without attachment.")
                resume_to_send = None
            else:
                resume_to_send = resume_abs_path
                resume_display_name = os.path.basename(resume_to_send)

        effective_daily_limit = (
            request.daily_limit
            if request.daily_limit is not None
            else (active_user.daily_limit if active_user and active_user.daily_limit else 250)
        )
        current_daily_sent = await OutreachRepository.get_daily_sent_count(session, user_id=user_id)
        sender_display = request.sender_email or "default configured SMTP"
        console.print(f"[bold green]Starting Dynamic Email Outreach Engine...[/bold green] Sender: {sender_display} | Daily sent today: {current_daily_sent}/{effective_daily_limit}")

        # Ensure single master Excel file is initialized and synced with DB
        try:
            await ExportExcelHandler.sync_master_excel(session)
        except Exception as e:
            logger.warning(f"Could not pre-sync master Excel: {e}")

        while True:
            # Check daily rate limit
            current_daily_sent = await OutreachRepository.get_daily_sent_count(session, user_id=user_id)
            if current_daily_sent >= effective_daily_limit:
                console.print(f"[bold yellow]Daily sending limit of {effective_daily_limit} reached. Pausing until tomorrow.[/bold yellow]")
                break

            # Fetch next pending recipient with concurrency lock
            lead = await OutreachRepository.get_next_pending_lead(
                session,
                user_id=user_id,
                target_ids=target_uuids,
            )
            if not lead:
                console.print("[cyan]No pending leads remaining in the database.[/cyan]")
                break

            is_valid, reason, _ = await EmailExtractor.validate_email_deliverability(lead.email)
            if not is_valid:
                failed_count += 1
                err_msg = f"Skipped (pre-send check): {reason}"
                console.print(f"[bold yellow]⚠ {lead.email}:[/bold yellow] {err_msg}")
                await OutreachRepository.mark_failed(session, lead.id, err_msg)
                ExportExcelHandler.update_lead_email_status(
                    file_path="exports/leads_master.xlsx",
                    email=lead.email,
                    status="FAILED",
                )
                continue

            company_name = lead.company.name if lead.company else "your company"
            hr_name = lead.full_name or "Hiring Team"
            city = lead.company.city if (lead.company and lead.company.city) else "India"
            role_title = SendEmailsHandler.resolve_target_role(lead.role_title, request.target_role)
            active_sender_name = request.sender_name or settings.SENDER_NAME

            context = {
                "hr_name": hr_name,
                "company_name": company_name,
                "role_title": role_title,
                "city": city,
                "sender_name": active_sender_name,
                "sender_phone": request.sender_phone or settings.SENDER_PHONE,
                "sender_portfolio": request.sender_portfolio or settings.SENDER_PORTFOLIO,
                "sender_linkedin": request.sender_linkedin or settings.SENDER_LINKEDIN,
                "sender_github": request.sender_github or settings.SENDER_GITHUB,
                "sender_email": request.sender_email or "",
            }

            # Subject line interpolation
            if active_subject_template:
                try:
                    subject = SandboxedEnvironment(autoescape=True).from_string(active_subject_template).render(**context)
                except Exception:
                    subject = f"Application for {role_title} — {active_sender_name}"
            else:
                subject = f"Application for Full Stack Developer — {active_sender_name}"

            # Body HTML interpolation
            if active_template_html:
                try:
                    raw_content = SandboxedEnvironment(autoescape=True).from_string(active_template_html).render(**context)
                    html_content = ensure_html_formatted(raw_content)
                except Exception as te:
                    logger.warning(f"Error rendering custom template, using disk template: {te}")
                    html_content = SendEmailsHandler._render_template(
                        hr_name=hr_name,
                        company_name=company_name,
                        role_title=role_title,
                        city=city,
                        sender_name=request.sender_name,
                        sender_phone=request.sender_phone,
                        sender_portfolio=request.sender_portfolio,
                        sender_linkedin=request.sender_linkedin,
                        sender_github=request.sender_github,
                    )
            else:
                html_content = SendEmailsHandler._render_template(
                    hr_name=hr_name,
                    company_name=company_name,
                    role_title=role_title,
                    city=city,
                    sender_name=request.sender_name,
                    sender_phone=request.sender_phone,
                    sender_portfolio=request.sender_portfolio,
                    sender_linkedin=request.sender_linkedin,
                    sender_github=request.sender_github,
                )

            # Mark IN_PROGRESS in database
            await OutreachRepository.mark_in_progress(
                session=session,
                contact_id=lead.id,
                recipient_email=lead.email,
                subject_line=subject,
                resume_file_name=resume_display_name,
                user_id=user_id,
            )

            try:
                console.print(f"[green]Sending email to:[/green] {lead.email} ({company_name})...")
                await email_client.send_email(
                    recipient_email=lead.email,
                    subject=subject,
                    body_html=html_content,
                    resume_attachment_path=resume_to_send,
                )

                # Mark as SENT in database
                await OutreachRepository.mark_sent(
                    session=session,
                    contact_id=lead.id,
                    recipient_email=lead.email,
                    subject_line=subject,
                    resume_file_name=resume_display_name,
                    user_id=user_id,
                )
                
                # Real-time update in single master Excel file
                ExportExcelHandler.update_lead_email_status(
                    file_path="exports/leads_master.xlsx",
                    email=lead.email,
                    status="YES",
                    sent_at=datetime.now(timezone.utc),
                )

                sent_count += 1
                console.print(f"[bold green]✔ Successfully delivered to:[/bold green] {lead.email} [dim](updated in exports/leads_master.xlsx)[/dim]")

            except Exception as e:
                failed_count += 1
                error_str = str(e)
                console.print(f"[bold red]✘ Failed sending to {lead.email}:[/bold red] {error_str}")
                await OutreachRepository.mark_failed(session, lead.id, error_str)
                ExportExcelHandler.update_lead_email_status(
                    file_path="exports/leads_master.xlsx",
                    email=lead.email,
                    status="FAILED",
                )

            # Randomized throttle delay to keep personal inbox completely safe from spam classification
            delay = random.randint(request.min_delay_seconds, request.max_delay_seconds)
            console.print(f"[blue]Throttling for {delay} seconds before next email...[/blue]")
            await asyncio.sleep(delay)

        final_daily_total = await OutreachRepository.get_daily_sent_count(session)
        
        # Final sync of master Excel file
        try:
            await ExportExcelHandler.sync_master_excel(session)
        except Exception as e:
            logger.warning(f"Error during final master Excel sync: {e}")

        return SendEmailsResponse(
            sent_count=sent_count,
            failed_count=failed_count,
            daily_total_sent=final_daily_total,
            message=f"Dispatched {sent_count} emails ({failed_count} failed). Total sent today: {final_daily_total}/{effective_daily_limit}."
        )

