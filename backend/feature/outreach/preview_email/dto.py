from pydantic import BaseModel, Field

class PreviewEmailRequest(BaseModel):
    hr_name: str = Field(default="Priya Sharma", description="Recruiter or Hiring Team name")
    company_name: str = Field(default="Acme Tech Innovations", description="Target company name")
    role_title: str = Field(default="Full Stack Developer (Node.js / MERN)", description="Job role")
    city: str = Field(default="Bengaluru", description="Location")
    sender_name: str | None = None
    sender_phone: str | None = None
    sender_portfolio: str | None = None
    sender_linkedin: str | None = None
    sender_github: str | None = None
    template_id: str | None = None
    custom_subject: str | None = None
    custom_body_html: str | None = None

class PreviewEmailResponse(BaseModel):
    subject: str
    html: str


class TailorEmailRequest(BaseModel):
    company_name: str = Field(default="Acme Tech", min_length=1)
    role_title: str = Field(default="Full Stack / AI Engineer", min_length=1)
    city: str = Field(default="Bengaluru")
    current_body_html: str | None = None


class TailorEmailResponse(BaseModel):
    body_html: str
    chunks_used: int
