from typing import Optional
from pydantic import BaseModel, Field

class SeedLeadItem(BaseModel):
    company_name: str
    email: str
    full_name: Optional[str] = None
    role_title: Optional[str] = "Full Stack Developer"
    city: Optional[str] = "Remote / India"
    domain: Optional[str] = None
    career_page_url: Optional[str] = None
    company_size: Optional[str] = "1-50"
    retention_score: Optional[float] = 75.0

class SeedLeadsJsonRequest(BaseModel):
    leads: list[SeedLeadItem]

class ImportExcelResponse(BaseModel):
    imported_count: int = Field(description="Number of newly inserted leads into database")
    skipped_existing_count: int = Field(description="Number of leads skipped because email already exists in DB")
    invalid_count: int = Field(default=0, description="Number of invalid rows (e.g. missing or malformed email)")
    total_rows: int = Field(description="Total rows processed from file")
    imported_emails: list[str] = Field(default_factory=list)
    skipped_emails: list[str] = Field(default_factory=list)
    message: str
