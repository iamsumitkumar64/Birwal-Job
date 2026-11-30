from pydantic import BaseModel, Field

class FindLeadsRequest(BaseModel):
    roles: list[str] = Field(
        default=[
            "Full Stack Developer", "Node.js Developer", "MERN Developer",
            "Backend Developer", "React Node Developer"
        ],
        description="Target job roles to discover"
    )
    cities: list[str] = Field(
        default=[
            "Noida", "Gurugram", "Bengaluru", "Delhi", "Pune",
            "Hyderabad", "Remote", "Ahmedabad", "Chandigarh", "Mumbai"
        ],
        description="Target cities for job listings"
    )
    days_old: int = Field(default=7, description="Only consider listings posted within N days")
    target_leads: int = Field(default=5000, description="Target total verified leads")
    export_excel_after: bool = Field(default=True, description="Automatically partition leads into Excel batches of 500")
    use_ai: bool = Field(default=True, description="Use Gemini LLM query expansion and structured extraction fallback when configured")

class FindLeadsResponse(BaseModel):
    scraped_new_leads: int
    total_verified_leads: int
    visited_urls_count: int
    message: str

