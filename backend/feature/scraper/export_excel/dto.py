from typing import Literal
from pydantic import BaseModel, Field

class ExportExcelRequest(BaseModel):
    batch_size: int = Field(default=500, description="Number of leads per Excel file")
    output_dir: str = Field(default="exports", description="Destination directory for Excel files")
    status_mode: Literal["actual", "pending"] = Field(
        default="actual",
        description="'actual' keeps DB send status; 'pending' exports all leads as Pending/NO",
    )

class ExportExcelResponse(BaseModel):
    total_leads_exported: int
    files_created: list[str]
    message: str

