import uuid
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from jinja2.sandbox import SandboxedEnvironment

from infrastructure.database.config.config import get_async_session, settings
from infrastructure.email_client.formatter import ensure_html_formatted
from infrastructure.repository.models import EmailTemplate, User
from infrastructure.security.deps import get_current_user
from feature.outreach.preview_email.dto import PreviewEmailRequest, PreviewEmailResponse
from feature.outreach.send_emails.handler import SendEmailsHandler

router = APIRouter()

@router.post("/preview", response_model=PreviewEmailResponse)
async def preview_email_endpoint(
    request: PreviewEmailRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    sender_name = request.sender_name or (current_user.full_name if current_user and current_user.full_name else None) or settings.SENDER_NAME
    sender_portfolio = request.sender_portfolio or (current_user.portfolio_url if current_user and current_user.portfolio_url else None) or settings.SENDER_PORTFOLIO
    sender_github = request.sender_github or (current_user.github_url if current_user and current_user.github_url else None) or settings.SENDER_GITHUB
    sender_linkedin = request.sender_linkedin or (current_user.linkedin_url if current_user and current_user.linkedin_url else None) or settings.SENDER_LINKEDIN
    sender_phone = request.sender_phone or (current_user.phone if current_user and current_user.phone else None) or settings.SENDER_PHONE

    body_template_str = request.custom_body_html
    subject_template_str = request.custom_subject

    # Check if template_id is requested
    if not body_template_str and request.template_id:
        try:
            tmpl_uuid = uuid.UUID(request.template_id)
            tmpl = await session.get(EmailTemplate, tmpl_uuid)
            if tmpl:
                body_template_str = tmpl.body_html
                subject_template_str = tmpl.subject_template
        except Exception:
            pass

    # If no custom template specified, check user's default template
    if not body_template_str and current_user:
        from sqlalchemy import select
        res = await session.execute(
            select(EmailTemplate).where(EmailTemplate.user_id == current_user.id, EmailTemplate.is_default == True)
        )
        def_tmpl = res.scalar_one_or_none()
        if def_tmpl:
            body_template_str = def_tmpl.body_html
            subject_template_str = def_tmpl.subject_template

    context = {
        "hr_name": request.hr_name,
        "company_name": request.company_name,
        "role_title": request.role_title,
        "city": request.city,
        "sender_name": sender_name,
        "sender_phone": sender_phone,
        "sender_portfolio": sender_portfolio,
        "sender_linkedin": sender_linkedin,
        "sender_github": sender_github,
        "sender_email": (current_user.email if current_user else settings.MAIL_USERNAME) or "applicant@example.com",
    }

    if body_template_str:
        try:
            jinja_env = SandboxedEnvironment(autoescape=True)
            rendered = jinja_env.from_string(body_template_str).render(**context)
            html = ensure_html_formatted(rendered)
        except Exception as e:
            html = f"<div style='color: red; padding: 20px;'><strong>Template Syntax Error:</strong> {e}</div>"
    else:
        html = SendEmailsHandler._render_template(
            hr_name=request.hr_name,
            company_name=request.company_name,
            role_title=request.role_title,
            city=request.city,
            sender_name=sender_name,
            sender_phone=sender_phone,
            sender_portfolio=sender_portfolio,
            sender_linkedin=sender_linkedin,
            sender_github=sender_github,
        )

    if subject_template_str:
        try:
            subject = SandboxedEnvironment(autoescape=True).from_string(subject_template_str).render(**context)
        except Exception:
            subject = f"Application for {request.role_title} — {sender_name}"
    else:
        subject = f"Application for {request.role_title} — {sender_name}"

    return PreviewEmailResponse(subject=subject, html=html)
