from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.database.config.config import get_async_session
from infrastructure.service.events.event_bus import publish_event
from infrastructure.repository.models import User
from infrastructure.service.security.deps import get_current_user
from feature.scraper.import_excel.dto import (
    ImportExcelResponse,
    SeedLeadsJsonRequest,
)
from feature.scraper.import_excel.handler import ImportExcelHandler

router = APIRouter()

@router.post("/import-excel", response_model=ImportExcelResponse)
async def import_excel_endpoint(
    file: UploadFile = File(..., description="Excel (.xlsx, .xls), CSV (.csv), or JSON (.json) file containing company and recruiter leads"),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    filename = file.filename or "leads.xlsx"
    if not filename.lower().endswith((".xlsx", ".xls", ".csv", ".json")):
        raise HTTPException(
            status_code=400,
            detail="Invalid file format. Please upload an Excel (.xlsx, .xls), CSV (.csv), or JSON (.json) file.",
        )

    try:
        content = await file.read()
        user_id = current_user.id if current_user else None
        res = await ImportExcelHandler.process_file(session, content, filename, user_id=user_id)
        if res.imported_count > 0:
            await publish_event(
                session,
                user_id,
                "leads:imported",
                {
                    "imported_count": res.imported_count,
                    "skipped_existing_count": res.skipped_existing_count,
                    "invalid_count": res.invalid_count,
                },
            )
        return res
    except ValueError as ve:
        raise HTTPException(status_code=422, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to process import file: {str(e)}")

@router.post("/seed-leads", response_model=ImportExcelResponse)
async def seed_leads_json_endpoint(
    request: SeedLeadsJsonRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    """Programmatic JSON endpoint to seed leads, checking and skipping existing emails."""
    user_id = current_user.id if current_user else None
    res = await ImportExcelHandler.seed_leads(session, request.leads, user_id=user_id)
    if res.imported_count > 0:
        await publish_event(
            session,
            user_id,
            "leads:imported",
            {
                "imported_count": res.imported_count,
                "skipped_existing_count": res.skipped_existing_count,
                "invalid_count": res.invalid_count,
            },
        )
    return res
