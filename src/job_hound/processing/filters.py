"""Filtering engine for job leads."""

import re
import structlog
from datetime import datetime, timedelta
from typing import Callable

from job_hound.core.models import (
    ExperienceLevel,
    FilterCriteria,
    JobLead,
    JobType,
    WorkLocation,
)

logger = structlog.get_logger()


class FilterEngine:
    """Engine for filtering job leads based on criteria."""

    def __init__(self):
        self.logger = structlog.get_logger()
        self._custom_filters: list[Callable[[JobLead], bool]] = []

    def add_custom_filter(self, filter_fn: Callable[[JobLead], bool]) -> None:
        """Add a custom filter function."""
        self._custom_filters.append(filter_fn)

    def filter_leads(
        self,
        leads: list[JobLead],
        criteria: FilterCriteria,
    ) -> tuple[list[JobLead], list[JobLead]]:
        """Filter leads based on criteria.

        Returns:
            Tuple of (matching_leads, rejected_leads)
        """
        matching: list[JobLead] = []
        rejected: list[JobLead] = []

        for lead in leads:
            if self._matches_criteria(lead, criteria):
                matching.append(lead)
            else:
                rejected.append(lead)

        self.logger.info(
            "filter_complete",
            total=len(leads),
            matching=len(matching),
            rejected=len(rejected),
        )

        return matching, rejected

    def _matches_criteria(self, lead: JobLead, criteria: FilterCriteria) -> bool:
        """Check if a lead matches all filter criteria."""
        return criteria.matches(lead) and all(f(lead) for f in self._custom_filters)


class SmartFilters:
    """Pre-built smart filters for common scenarios."""

    @staticmethod
    def high_quality_only(min_description_length: int = 300) -> Callable[[JobLead], bool]:
        """Filter for high-quality listings with good descriptions."""

        def filter_fn(lead: JobLead) -> bool:
            return len(lead.description) >= min_description_length

        return filter_fn

    @staticmethod
    def recent_only(days: int = 14) -> Callable[[JobLead], bool]:
        """Filter for recent postings only."""
        cutoff = datetime.utcnow() - timedelta(days=days)

        def filter_fn(lead: JobLead) -> bool:
            if not lead.posting_date:
                return True  # Include if no date available
            return lead.posting_date >= cutoff

        return filter_fn

    @staticmethod
    def salary_visible() -> Callable[[JobLead], bool]:
        """Filter for listings with visible salary."""

        def filter_fn(lead: JobLead) -> bool:
            return lead.salary_min is not None or lead.salary_max is not None

        return filter_fn

    @staticmethod
    def tech_stack_match(
        required: list[str],
        match_threshold: float = 0.5,
    ) -> Callable[[JobLead], bool]:
        """Filter based on technology stack match."""
        required_lower = {t.lower() for t in required}

        def filter_fn(lead: JobLead) -> bool:
            if not lead.technologies:
                return False

            lead_techs = {t.lower() for t in lead.technologies}
            matches = len(required_lower & lead_techs)
            return matches / len(required_lower) >= match_threshold

        return filter_fn

    @staticmethod
    def exclude_keywords(keywords: list[str]) -> Callable[[JobLead], bool]:
        """Exclude listings containing certain keywords."""
        keywords_lower = [k.lower() for k in keywords]

        def filter_fn(lead: JobLead) -> bool:
            text = f"{lead.title} {lead.description}".lower()
            return not any(kw in text for kw in keywords_lower)

        return filter_fn

    @staticmethod
    def government_friendly() -> Callable[[JobLead], bool]:
        """Filter for positions friendly to government background."""
        positive_keywords = [
            "clearance",
            "government",
            "federal",
            "public sector",
            "defense",
            "intelligence",
            "contractor",
            "ts/sci",
            "secret",
            "top secret",
            "dod",
            "agency",
        ]

        def filter_fn(lead: JobLead) -> bool:
            text = f"{lead.title} {lead.description} {lead.company}".lower()
            return any(kw in text for kw in positive_keywords)

        return filter_fn


class CompensationAnalyzer:
    """Analyze and normalize compensation information."""

    def __init__(self):
        self.logger = structlog.get_logger()

    def extract_salary(self, text: str) -> tuple[int | None, int | None, str]:
        """Extract salary range from text.

        Returns:
            Tuple of (min_salary, max_salary, currency)
        """
        # Patterns for salary extraction
        patterns = [
            # $100k - $150k
            r"\$?(\d{2,3})[kK]\s*[-–—]\s*\$?(\d{2,3})[kK]",
            # $100,000 - $150,000
            r"\$?(\d{2,3}),?000\s*[-–—]\s*\$?(\d{2,3}),?000",
            # 100k-150k
            r"(\d{2,3})[kK]\s*[-–—]\s*(\d{2,3})[kK]",
            # $100K to $150K
            r"\$?(\d{2,3})[kK]\s+to\s+\$?(\d{2,3})[kK]",
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                min_val = int(match.group(1))
                max_val = int(match.group(2))

                # Normalize to full numbers
                if min_val < 1000:
                    min_val *= 1000
                if max_val < 1000:
                    max_val *= 1000

                return min_val, max_val, "USD"

        # Single value patterns
        single_patterns = [
            r"\$?(\d{3}),?000\s*(?:per year|annually|/year)",
            r"\$?(\d{2,3})[kK]\s*(?:per year|annually|/year)",
        ]

        for pattern in single_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                val = int(match.group(1))
                if val < 1000:
                    val *= 1000
                return val, val, "USD"

        return None, None, "USD"

    def normalize_salary(
        self,
        lead: JobLead,
        target_currency: str = "USD",
    ) -> JobLead:
        """Normalize salary information on a lead."""
        if lead.salary_min is None and lead.salary_max is None:
            # Try to extract from description
            min_sal, max_sal, currency = self.extract_salary(lead.description)
            lead.salary_min = min_sal
            lead.salary_max = max_sal
            lead.salary_currency = currency

        return lead

    def estimate_total_comp(self, lead: JobLead) -> int | None:
        """Estimate total annual compensation."""
        if lead.salary_max:
            return lead.salary_max
        if lead.salary_min:
            return lead.salary_min
        return None

    def rate_opportunity(self, lead: JobLead) -> dict[str, float]:
        """Rate a job opportunity across multiple dimensions."""
        scores = {
            "compensation": 0.0,
            "information_quality": 0.0,
            "remote_friendly": 0.0,
            "growth_potential": 0.0,
        }

        # Compensation score (0-10)
        tc = self.estimate_total_comp(lead)
        if tc:
            if tc >= 200000:
                scores["compensation"] = 10.0
            elif tc >= 150000:
                scores["compensation"] = 8.0
            elif tc >= 120000:
                scores["compensation"] = 6.0
            elif tc >= 100000:
                scores["compensation"] = 4.0
            else:
                scores["compensation"] = 2.0

        # Information quality score
        if len(lead.description) > 1000:
            scores["information_quality"] = 10.0
        elif len(lead.description) > 500:
            scores["information_quality"] = 7.0
        elif len(lead.description) > 200:
            scores["information_quality"] = 4.0
        else:
            scores["information_quality"] = 2.0

        # Remote friendly score
        if lead.work_location == WorkLocation.REMOTE:
            scores["remote_friendly"] = 10.0
        elif lead.work_location == WorkLocation.HYBRID:
            scores["remote_friendly"] = 5.0

        # Growth potential (based on level)
        if lead.experience_level in [ExperienceLevel.SENIOR, ExperienceLevel.STAFF]:
            scores["growth_potential"] = 8.0
        elif lead.experience_level == ExperienceLevel.PRINCIPAL:
            scores["growth_potential"] = 9.0
        elif lead.experience_level == ExperienceLevel.EXECUTIVE:
            scores["growth_potential"] = 10.0
        else:
            scores["growth_potential"] = 5.0

        scores["overall"] = sum(scores.values()) / len(scores)
        return scores
