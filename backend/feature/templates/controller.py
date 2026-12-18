import uuid
import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.database.config.config import get_async_session
from infrastructure.repository.models import EmailTemplate, User
from infrastructure.service.security.deps import get_current_user
from feature.templates.dto import (
    DEFAULT_OUTREACH_HTML,
    TemplateCreateRequest,
    TemplateListResponse,
    TemplateResponse,
    TemplateUpdateRequest,
)

logger = logging.getLogger("templates")
router = APIRouter(prefix="/templates", tags=["Email Templates"])

async def ensure_user_has_default_template(session: AsyncSession, user_id: uuid.UUID) -> EmailTemplate:
    """Ensure the user has at least one default template seeded."""
    stmt = select(EmailTemplate).where(EmailTemplate.user_id == user_id)
    res = await session.execute(stmt)
    existing = res.scalars().all()
    if existing:
        # Check if one is default
        default_tmpl = next((t for t in existing if t.is_default), existing[0])
        return default_tmpl

    # Seed default template
    default_tmpl = EmailTemplate(
        user_id=user_id,
        name="Standard Full Stack Outreach",
        subject_template="Application for {{ role_title }} — {{ sender_name }}",
        body_html=DEFAULT_OUTREACH_HTML,
        body_text=None,
        is_default=True,
    )
    session.add(default_tmpl)
    await session.commit()
    await session.refresh(default_tmpl)
    logger.info(f"Seeded default email template for user {user_id}")
    return default_tmpl

@router.get("", response_model=TemplateListResponse)
async def list_templates(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    """List all email templates belonging to the logged-in user."""
    await ensure_user_has_default_template(session, current_user.id)

    stmt = select(EmailTemplate).where(EmailTemplate.user_id == current_user.id).order_by(
        EmailTemplate.is_default.desc(), EmailTemplate.created_at.asc()
    )
    result = await session.execute(stmt)
    templates = result.scalars().all()

    return TemplateListResponse(
        templates=[TemplateResponse.model_validate(t) for t in templates],
        total=len(templates),
    )

@router.post("", response_model=TemplateResponse, status_code=status.HTTP_201_CREATED)
async def create_template(
    body: TemplateCreateRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    """Create a new custom email template."""
    # If set as default, unset other defaults
    if body.is_default:
        await session.execute(
            update(EmailTemplate)
            .where(EmailTemplate.user_id == current_user.id)
            .values(is_default=False)
        )

    template = EmailTemplate(
        user_id=current_user.id,
        name=body.name.strip(),
        subject_template=body.subject_template.strip(),
        body_html=body.body_html.strip(),
        body_text=body.body_text.strip() if body.body_text else None,
        is_default=body.is_default,
    )
    session.add(template)
    await session.commit()
    await session.refresh(template)
    return TemplateResponse.model_validate(template)

@router.get("/{template_id}", response_model=TemplateResponse)
async def get_template(
    template_id: uuid.UUID,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    """Retrieve a specific template by ID."""
    stmt = select(EmailTemplate).where(
        EmailTemplate.id == template_id, EmailTemplate.user_id == current_user.id
    )
    result = await session.execute(stmt)
    template = result.scalar_one_or_none()

    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found",
        )
    return TemplateResponse.model_validate(template)

@router.put("/{template_id}", response_model=TemplateResponse)
async def update_template(
    template_id: uuid.UUID,
    body: TemplateUpdateRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    """Update a custom email template."""
    stmt = select(EmailTemplate).where(
        EmailTemplate.id == template_id, EmailTemplate.user_id == current_user.id
    )
    result = await session.execute(stmt)
    template = result.scalar_one_or_none()

    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found",
        )

    if body.name is not None:
        template.name = body.name.strip()
    if body.subject_template is not None:
        template.subject_template = body.subject_template.strip()
    if body.body_html is not None:
        template.body_html = body.body_html.strip()
    if body.body_text is not None:
        template.body_text = body.body_text.strip() or None

    if body.is_default:
        await session.execute(
            update(EmailTemplate)
            .where(EmailTemplate.user_id == current_user.id)
            .values(is_default=False)
        )
        template.is_default = True

    session.add(template)
    await session.commit()
    await session.refresh(template)
    return TemplateResponse.model_validate(template)

@router.post("/{template_id}/set-default", response_model=TemplateResponse)
async def set_default_template(
    template_id: uuid.UUID,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    """Set a template as the user's active default."""
    stmt = select(EmailTemplate).where(
        EmailTemplate.id == template_id, EmailTemplate.user_id == current_user.id
    )
    result = await session.execute(stmt)
    template = result.scalar_one_or_none()

    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found",
        )

    await session.execute(
        update(EmailTemplate)
        .where(EmailTemplate.user_id == current_user.id)
        .values(is_default=False)
    )
    template.is_default = True
    session.add(template)
    await session.commit()
    await session.refresh(template)
    return TemplateResponse.model_validate(template)

@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template(
    template_id: uuid.UUID,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    """Delete a custom email template."""
    stmt = select(EmailTemplate).where(EmailTemplate.user_id == current_user.id)
    result = await session.execute(stmt)
    all_user_templates = result.scalars().all()

    target = next((t for t in all_user_templates if t.id == template_id), None)
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found",
        )

    if len(all_user_templates) <= 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You must have at least one email template in your account",
        )

    was_default = target.is_default
    await session.delete(target)

    # If the deleted template was default, make the first remaining one default
    if was_default:
        remaining = [t for t in all_user_templates if t.id != template_id]
        if remaining:
            remaining[0].is_default = True
            session.add(remaining[0])

    await session.commit()
    return None
