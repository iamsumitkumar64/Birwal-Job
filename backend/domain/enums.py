from enum import Enum

class ScrapeStatus(str, Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"

class EmailStatus(str, Enum):
    PENDING = "PENDING"
    SENT = "SENT"
    FAILED = "FAILED"
    BOUNCED = "BOUNCED"
    REPLIED = "REPLIED"

class CompanySize(str, Enum):
    STARTUP = "1-50"
    MID_SIZE = "51-200"
    LARGE = "201+"
    UNKNOWN = "UNKNOWN"

class LeadSource(str, Enum):
    CAREER_PAGE = "career_page"
    JOB_BOARD = "job_board"
    LINKEDIN = "linkedin"
    GOOGLE = "google"

