import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from jinja2.sandbox import SandboxedEnvironment

from infrastructure.service.ai import generate_text, is_ai_configured
from infrastructure.database.config.config import get_async_session, settings
from infrastructure.service.email_client.formatter import ensure_html_formatted
from infrastructure.repository.models import EmailTemplate, User
from infrastructure.repository.vector_repo import VectorRepository
from infrastructure.service.security.deps import get_current_user
from feature.outreach.preview_email.dto import (
    PreviewEmailRequest,
    PreviewEmailResponse,
    TailorEmailRequest,
    TailorEmailResponse,
)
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


@router.post("/tailor", response_model=TailorEmailResponse)
async def tailor_email_with_rag(
    request: TailorEmailRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    """Tailor the outreach HTML template using top-k pgvector resume chunks."""
    if not is_ai_configured():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="GEMINI_API_KEY is not configured in backend/.env",
        )

    query = f"{request.role_title} {request.company_name} {request.city}"
    chunks = await VectorRepository.search_chunks(
        session=session,
        user_id=current_user.id,
        query=query,
        source_type="resume",
        top_k=4,
    )
    if not chunks:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No resume chunks indexed yet. Upload or re-index your PDF resume in Settings first.",
        )

    resume_context = "\n\n".join(f"- {c['content']}" for c in chunks)
    prompt = (
        f"You are tailoring a concise cold outreach HTML email for the role '{request.role_title}' "
        f"at '{request.company_name}' in '{request.city}'.\n"
        "Use ONLY facts from the candidate's indexed resume chunks below. Highlight the most relevant "
        "skills (including backend/distributed systems, full-stack, and RAG/LLM/AI if present in the resume).\n"
        "IMPORTANT: Preserve Jinja placeholders {{ hr_name }}, {{ company_name }}, {{ role_title }}, "
        "{{ city }}, {{ sender_name }}, {{ sender_phone }}, {{ sender_portfolio }}, {{ sender_github }}, "
        "{{ sender_linkedin }} so the template works across leads.\n"
        "Return ONLY clean HTML body tags (<p>, <ul>, <li>, <strong>, <div>) without markdown fences.\n\n"
        f"INDEXED RESUME CHUNKS:\n{resume_context}\n\n"
        f"CURRENT TEMPLATE (for structure reference):\n{(request.current_body_html or '')[:2500]}"
    )
    tailored = await generate_text(prompt, temperature=0.25)
    if not tailored:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Gemini did not return a tailored template. Check GEMINI_API_KEY.",
        )

    cleaned = tailored.replace("```html", "").replace("```", "").strip()
    return TailorEmailResponse(body_html=cleaned, chunks_used=len(chunks))
