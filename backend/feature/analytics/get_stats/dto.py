from pydantic import BaseModel

class GetStatsResponse(BaseModel):
    total_verified_leads: int
    total_visited_urls: int
    total_companies: int
    total_emails_sent: int
    emails_sent_today: int

