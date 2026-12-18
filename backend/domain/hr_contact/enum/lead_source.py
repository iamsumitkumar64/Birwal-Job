from enum import Enum


class LeadSource(str, Enum):
    CRAWLER = "CRAWLER"
    EXCEL = "EXCEL"
    MANUAL = "MANUAL"
