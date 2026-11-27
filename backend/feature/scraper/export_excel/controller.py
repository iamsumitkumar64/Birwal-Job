import os
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from infrastructure.database.config.config import get_async_session
from feature.scraper.export_excel.dto import ExportExcelRequest, ExportExcelResponse
from feature.scraper.export_excel.handler import ExportExcelHandler

router = APIRouter()

@router.post("/export-excel", response_model=ExportExcelResponse)
async def export_excel_endpoint(
    request: ExportExcelRequest,
    session: AsyncSession = Depends(get_async_session)
):
    total, files = await ExportExcelHandler.export_batches(
        session=session,
        output_dir=request.output_dir,
        batch_size=request.batch_size,
        status_mode=request.status_mode,
    )
    return ExportExcelResponse(
        total_leads_exported=total,
        files_created=files,
        message=f"Exported {total} leads ({request.status_mode} status) across {len(files)} Excel files."
    )

@router.get("/export/download")
async def download_excel_endpoint(
    status_mode: Literal["actual", "pending"] = Query(default="actual"),
    session: AsyncSession = Depends(get_async_session)
):
    """
    Synchronizes the database leads into the master Excel workbook and streams it as a direct download.
    """
    filename = "leads_master_pending.xlsx" if status_mode == "pending" else "leads_master.xlsx"
    final_path, total, sent = await ExportExcelHandler.sync_master_excel(
        session=session,
        file_path=f"exports/{filename}",
        status_mode=status_mode,
    )
    if not os.path.exists(final_path):
        raise HTTPException(status_code=404, detail="Excel file could not be generated")

    return FileResponse(
        path=final_path,
        filename=filename,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
