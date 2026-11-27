import re

RED_FLAG_KEYWORDS = [
    "high turnover", "toxic", "unpaid overtime", "frequent firing", 
    "mass layoff", "layoffs", "6 months contract only", "unstable management",
    "notice period 90 days penalty", "salary delay", "delayed salary"
]

POSITIVE_STABILITY_KEYWORDS = [
    "work life balance", "great culture", "employee first", "health insurance",
    "annual bonus", "career growth", "mentorship", "learning stipend",
    "flexible hours", "hybrid work", "remote friendly", "esop"
]

class RetentionFilter:
    @staticmethod
    def evaluate_retention(
        company_text: str,
        employee_count_str: str | None = None,
        years_in_business: int | None = None
    ) -> tuple[float, bool, str]:
        """
        Evaluate company employee retention stability score (0.0 to 100.0).
        Returns: (score, is_acceptable, reason)
        """
        score = 70.0  # Default neutral-positive score
        reasons = []

        lower_text = company_text.lower()

        # Check for red flags
        for flag in RED_FLAG_KEYWORDS:
            if flag in lower_text:
                score -= 30.0
                reasons.append(f"Red flag detected: '{flag}'")

        # Check for positive retention signals
        for pos in POSITIVE_STABILITY_KEYWORDS:
            if pos in lower_text:
                score += 5.0
                reasons.append(f"Positive signal: '{pos}'")

        # Cap score between 0 and 100
        score = max(0.0, min(100.0, score))

        # Acceptable threshold is 55.0
        is_acceptable = score >= 55.0
        reason_summary = "; ".join(reasons) if reasons else "Standard startup stability baseline"

        return score, is_acceptable, reason_summary

    @staticmethod
    def parse_company_size(size_text: str) -> str:
        """Categorize company size into Startup (1-50), Mid-size (51-200), or Large (201+)."""
        lower = size_text.lower()
        if any(term in lower for term in ["1-10", "11-50", "1-50", "seed", "early stage"]):
            return "1-50"
        elif any(term in lower for term in ["51-200", "50-200", "growth", "series a", "series b"]):
            return "51-200"
        elif any(term in lower for term in ["201-500", "500+", "1000+", "enterprise"]):
            return "201+"
        return "1-50"  # Default assumption for startups

