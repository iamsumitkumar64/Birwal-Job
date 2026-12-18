from enum import Enum


class CompanySize(str, Enum):
    STARTUP = "STARTUP"
    MID = "MID"
    ENTERPRISE = "ENTERPRISE"
