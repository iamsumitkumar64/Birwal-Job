import uuid
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field

class LeadItem(BaseModel):
    id: str
    company_id: str
    company_name: str
    company_domain: str
    career_page_url: Optional[str] = None
    city: Optional[str] = None
    company_size: Optional[str] = "1-50"
    retention_score: float = 70.0
    email: str
    full_name: Optional[str] = None
    role_title: str
    source_type: str = "career_page"
    source_url: Optional[str] = None
    is_verified: bool = True
    discovered_at: Optional[datetime] = None
    mail_status: str = "PENDING"
    mail_sent_at: Optional[datetime] = None
    mail_error: Optional[str] = None

class ListLeadsResponse(BaseModel):
    total: int
    page: int
    page_size: int
    total_pages: int
    leads: list[LeadItem]
