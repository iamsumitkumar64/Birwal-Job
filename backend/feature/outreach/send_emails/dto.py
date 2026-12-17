from typing import Literal
from pydantic import BaseModel, Field, model_validator

class SendEmailsRequest(BaseModel):
    # Dynamic SMTP Credentials & Sender Profile
    sender_email: str | None = Field(default=None, description="Sender email address / SMTP username")
    sender_password: str | None = Field(default=None, description="App password / SMTP password")
    sender_name: str | None = Field(default=None, description="Sender display name")
    smtp_server: str = Field(default="smtp.gmail.com", description="SMTP host server")
    smtp_port: int = Field(default=587, description="SMTP port")
    sender_phone: str | None = None
    sender_portfolio: str | None = None
    sender_linkedin: str | None = None
    sender_github: str | None = None

    # Custom Template Override
    template_id: str | None = Field(default=None, description="UUID of custom template in database")
    custom_subject: str | None = Field(default=None, description="Ad-hoc subject line template")
    custom_body_html: str | None = Field(default=None, description="Ad-hoc email body HTML template")

    # Outreach Execution parameters
    lead_ids: list[str] | None = Field(default=None, description="Specific lead UUIDs to target")
    daily_limit: int | None = Field(
        default=None,
        ge=1,
        le=1000,
        description="Max emails to send today (defaults to user's DB setting when omitted)",
    )
    min_delay_seconds: int = Field(default=35, ge=35, description="Minimum randomized wait between emails (35s+)")
    max_delay_seconds: int = Field(default=75, ge=35, description="Maximum randomized wait between emails")
    resume_path: str = Field(default="assets/resumes/resume.pdf", description="Path to your PDF resume")
    target_role: str | None = Field(default=None, description="Job role you are applying for")
    send_order: Literal["newest", "oldest"] = Field(default="newest", description="Send to newest/fresh leads first or oldest first")
    idempotency_key: str | None = Field(default=None, description="Optional client idempotency key")

    @model_validator(mode="after")
    def _validate_delay_range(self) -> "SendEmailsRequest":
        if self.max_delay_seconds < self.min_delay_seconds:
            raise ValueError("max_delay_seconds must be >= min_delay_seconds")
        return self

class SendEmailsResponse(BaseModel):
    inbox_id: str | None = None
    status: str = "QUEUED"
    sent_count: int = 0
    failed_count: int = 0
    daily_total_sent: int = 0
    message: str

class CronWorkerStatus(BaseModel):
    worker_name: str = "outreach_cron"
    worker_id: str | None = None
    status: str = "OFFLINE"
    interval_seconds: int = 120
    max_batch_per_tick: int = 2
    last_started_at: str | None = None
    last_finished_at: str | None = None
    next_run_at: str | None = None
    idle_seconds: int | None = None
    next_run_in_seconds: int | None = None
    last_sent_count: int = 0
    last_failed_count: int = 0
    active_users_count: int = 0
    updated_at: str | None = None


class OutreachStatusResponse(BaseModel):
    pending_inbox: int = 0
    pending: int = 0
    locked: int = 0
    sent: int = 0
    dead: int = 0
    cancelled: int = 0
    daily_sent: int = 0
    daily_limit: int = 250
    min_delay_seconds: int = 35
    max_delay_seconds: int = 75
    next_retry_at: str | None = None
    cooldown_until: str | None = None
    circuit_breaker_reason: str | None = None
    cron: CronWorkerStatus | None = None

class OutreachCancelResponse(BaseModel):
    cancelled_count: int
    message: str

