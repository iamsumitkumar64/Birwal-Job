from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.database.config.config import get_async_session
from infrastructure.repository.models import User
from infrastructure.security.deps import get_current_user
from feature.scraper.import_excel.dto import (
    ImportExcelResponse,
    SeedLeadsJsonRequest,
)
from feature.scraper.import_excel.handler import ImportExcelHandler

router = APIRouter()

@router.post("/import-excel", response_model=ImportExcelResponse)
async def import_excel_endpoint(
    file: UploadFile = File(..., description="Excel (.xlsx, .xls) or CSV file containing company and recruiter leads"),
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    filename = file.filename or "leads.xlsx"
    if not (filename.lower().endswith(".xlsx") or filename.lower().endswith(".xls") or filename.lower().endswith(".csv")):
        raise HTTPException(
            status_code=400,
            detail="Invalid file format. Please upload an Excel (.xlsx, .xls) or CSV (.csv) file.",
        )

    try:
        content = await file.read()
        user_id = current_user.id if current_user else None
        return await ImportExcelHandler.process_file(session, content, filename, user_id=user_id)
    except ValueError as ve:
        raise HTTPException(status_code=422, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to process Excel file: {str(e)}")

@router.post("/seed-leads", response_model=ImportExcelResponse)
async def seed_leads_json_endpoint(
    request: SeedLeadsJsonRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user),
):
    """Programmatic JSON endpoint to seed leads, checking and skipping existing emails."""
    user_id = current_user.id if current_user else None
    return await ImportExcelHandler.seed_leads(session, request.leads, user_id=user_id)
