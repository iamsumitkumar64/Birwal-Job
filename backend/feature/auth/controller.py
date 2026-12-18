import os
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feature.auth.dto import AuthResponse, LoginRequest, RegisterRequest, UpdateProfileRequest, UserResponse
from infrastructure.service.ai import is_ai_configured
from infrastructure.database.config.config import get_async_session
from infrastructure.service.events.event_bus import publish_event
from infrastructure.repository.models import User
from infrastructure.repository.vector_repo import VectorRepository
from infrastructure.service.security.crypto import decrypt_secret, encrypt_secret
from infrastructure.service.security.deps import get_current_user
from infrastructure.service.security.jwt_token import create_access_token
from infrastructure.service.security.password import hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, session: AsyncSession = Depends(get_async_session)):
    normalized_email = body.email.strip().lower()
    if (await session.execute(select(User).where(User.email == normalized_email))).scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="An account with this email already exists")

    user = User(
        email=normalized_email,
        hashed_password=hash_password(body.password),
        full_name=body.full_name.strip() if body.full_name else None,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    token = create_access_token({"sub": str(user.id), "email": user.email})
    return AuthResponse(access_token=token, user=UserResponse.from_user(user))


@router.post("/login", response_model=AuthResponse)
async def login(body: LoginRequest, session: AsyncSession = Depends(get_async_session)):
    normalized_email = body.email.strip().lower()
    user = (await session.execute(select(User).where(User.email == normalized_email))).scalar_one_or_none()
    if not user or not verify_password(body.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Your account is disabled")
    token = create_access_token({"sub": str(user.id), "email": user.email})
    return AuthResponse(access_token=token, user=UserResponse.from_user(user))


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    return UserResponse.from_user(current_user)


@router.get("/smtp-password")
async def get_smtp_password(current_user: User = Depends(get_current_user)):
    decrypted = decrypt_secret(current_user.smtp_password) if current_user.smtp_password else ""
    return {"smtp_password": decrypted}


@router.post("/resume", response_model=UserResponse)
async def upload_resume(
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    filename = os.path.basename((file.filename or "resume.pdf").replace("\\", "/")) or "resume.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only PDF resume files (.pdf) are accepted")
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Resume file size must not exceed 10MB")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid PDF file header")

    resumes_dir = os.path.abspath(os.path.join("assets/resumes", str(current_user.id)))
    os.makedirs(resumes_dir, exist_ok=True)
    target_path = os.path.join(resumes_dir, filename)
    with open(target_path, "wb") as f:
        f.write(content)
    current_user.resume_path = os.path.relpath(target_path)
    current_user.resume_filename = filename
    await session.commit()
    await session.refresh(current_user)
    try:
        await VectorRepository.index_resume_pdf(session, current_user.id, target_path)
    except Exception:
        pass
    return UserResponse.from_user(current_user)


@router.get("/resume/rag-status")
async def resume_rag_status(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    chunks_count = await VectorRepository.count_chunks(session, current_user.id, source_type="resume")
    return {
        "chunks_count": chunks_count,
        "ai_configured": is_ai_configured(),
        "has_resume": bool(current_user.resume_path and os.path.exists(current_user.resume_path)),
    }


@router.post("/resume/reindex")
async def reindex_resume(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    if not current_user.resume_path or not os.path.exists(current_user.resume_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No uploaded resume found")
    chunks_count = await VectorRepository.index_resume_pdf(session, current_user.id, current_user.resume_path)
    return {
        "chunks_count": chunks_count,
        "ai_configured": is_ai_configured(),
    }


@router.get("/resume/download")
async def download_resume(current_user: User = Depends(get_current_user)):
    if not current_user.resume_path or not os.path.exists(current_user.resume_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No uploaded resume found")
    return FileResponse(path=current_user.resume_path, filename=current_user.resume_filename or "resume.pdf", media_type="application/pdf")


@router.put("/profile", response_model=UserResponse)
async def update_profile(
    body: UpdateProfileRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    if body.full_name is not None:
        current_user.full_name = body.full_name.strip() or None
    if body.phone is not None:
        current_user.phone = body.phone.strip() or None
    if body.portfolio_url is not None:
        current_user.portfolio_url = body.portfolio_url.strip() or None
    if body.github_url is not None:
        current_user.github_url = body.github_url.strip() or None
    if body.linkedin_url is not None:
        current_user.linkedin_url = body.linkedin_url.strip() or None
    if body.smtp_host is not None:
        current_user.smtp_host = body.smtp_host.strip() or "smtp.gmail.com"
    if body.smtp_port is not None:
        current_user.smtp_port = body.smtp_port
    if body.smtp_email is not None:
        current_user.smtp_email = body.smtp_email.strip() or None
    if body.smtp_password is not None:
        raw_pwd = body.smtp_password.strip()
        if raw_pwd:
            normalized_pwd = raw_pwd.replace(" ", "")
            effective_host = (current_user.smtp_host or "smtp.gmail.com").lower()
            if "gmail" in effective_host and len(normalized_pwd) != 16:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Gmail App Password must be 16 characters (spaces optional). Use a Google App Password, not your regular login password.",
                )
            current_user.smtp_password = encrypt_secret(normalized_pwd)
            current_user.consecutive_failures = 0
            current_user.cooldown_until = None
            current_user.circuit_breaker_reason = None
        else:
            current_user.smtp_password = None
    if body.daily_limit is not None:
        current_user.daily_limit = body.daily_limit
    if body.min_delay_seconds is not None:
        current_user.min_delay_seconds = max(35, body.min_delay_seconds)
    if body.max_delay_seconds is not None:
        min_d = current_user.min_delay_seconds or 35
        current_user.max_delay_seconds = max(min_d, body.max_delay_seconds)
    elif body.min_delay_seconds is not None and current_user.max_delay_seconds is not None:
        current_user.max_delay_seconds = max(current_user.min_delay_seconds, current_user.max_delay_seconds)
    if body.job_portals is not None:
        current_user.job_portals = body.job_portals.strip() or "getclera.com, wellfound.com, naukri.com"
    if body.discovery_roles is not None:
        current_user.discovery_roles = body.discovery_roles.strip() or None
    if body.discovery_cities is not None:
        current_user.discovery_cities = body.discovery_cities.strip() or None
    if body.discovery_target_leads is not None:
        current_user.discovery_target_leads = max(1, body.discovery_target_leads)

    session.add(current_user)
    await session.commit()
    await session.refresh(current_user)
    await publish_event(
        session,
        current_user.id,
        "settings:updated",
        {
            "daily_limit": current_user.daily_limit,
            "min_delay_seconds": current_user.min_delay_seconds,
            "max_delay_seconds": current_user.max_delay_seconds,
        },
    )
    return UserResponse.from_user(current_user)
