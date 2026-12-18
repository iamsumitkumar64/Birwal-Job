from enum import Enum


class ScrapeStatus(str, Enum):
    NEW = "NEW"
    SCRAPING = "SCRAPING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
