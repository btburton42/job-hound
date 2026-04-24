"""Tests for filtering engine."""

import pytest
from datetime import datetime, timedelta

from job_hound.core.models import JobLead, WorkLocation, JobType, ExperienceLevel
from job_hound.processing.filters import (
    FilterEngine,
    SmartFilters,
    CompensationAnalyzer,
)


class TestFilterEngine:
    """Tests for FilterEngine."""

    def test_filter_by_criteria(self):
        """Test filtering with criteria."""
        from job_hound.core.models import FilterCriteria

        engine = FilterEngine()

        criteria = FilterCriteria(remote_only=True)

        leads = [
            JobLead(title="Dev", company="Co", work_location=WorkLocation.REMOTE),
            JobLead(title="Dev", company="Co", work_location=WorkLocation.ONSITE),
            JobLead(title="Dev", company="Co", work_location=WorkLocation.REMOTE),
        ]

        matching, rejected = engine.filter_leads(leads, criteria)

        assert len(matching) == 2
        assert len(rejected) == 1

    def test_custom_filter(self):
        """Test adding custom filter functions."""
        engine = FilterEngine()

        # Add custom filter for leads with salary info
        engine.add_custom_filter(lambda lead: lead.salary_min is not None)

        from job_hound.core.models import FilterCriteria

        leads = [
            JobLead(title="Dev", company="Co", salary_min=100000),
            JobLead(title="Dev", company="Co", salary_min=None),
        ]

        matching, rejected = engine.filter_leads(leads, FilterCriteria())

        assert len(matching) == 1
        assert matching[0].salary_min == 100000


class TestSmartFilters:
    """Tests for SmartFilters."""

    def test_high_quality_filter(self):
        """Test high quality filter."""
        filter_fn = SmartFilters.high_quality_only(min_description_length=100)

        good_lead = JobLead(title="Dev", company="Co", description="x" * 200)
        bad_lead = JobLead(title="Dev", company="Co", description="x" * 50)

        assert filter_fn(good_lead) is True
        assert filter_fn(bad_lead) is False

    def test_recent_only_filter(self):
        """Test recent postings filter."""
        filter_fn = SmartFilters.recent_only(days=7)

        recent = JobLead(
            title="Dev",
            company="Co",
            posting_date=datetime.utcnow() - timedelta(days=3),
        )

        old = JobLead(
            title="Dev",
            company="Co",
            posting_date=datetime.utcnow() - timedelta(days=30),
        )

        assert filter_fn(recent) is True
        assert filter_fn(old) is False

    def test_salary_visible_filter(self):
        """Test salary visibility filter."""
        filter_fn = SmartFilters.salary_visible()

        with_salary = JobLead(title="Dev", company="Co", salary_min=100000)
        without_salary = JobLead(title="Dev", company="Co", salary_min=None)

        assert filter_fn(with_salary) is True
        assert filter_fn(without_salary) is False

    def test_tech_stack_match(self):
        """Test technology stack matching."""
        filter_fn = SmartFilters.tech_stack_match(
            required=["python", "django"],
            match_threshold=0.5,
        )

        matching = JobLead(
            title="Dev",
            company="Co",
            technologies=["python", "django", "postgres"],
        )

        partial = JobLead(
            title="Dev",
            company="Co",
            technologies=["python", "flask"],  # Only 1/2 matches
        )

        non_matching = JobLead(
            title="Dev",
            company="Co",
            technologies=["javascript", "react"],
        )

        assert filter_fn(matching) is True
        assert filter_fn(partial) is True  # 50% matches
        assert filter_fn(non_matching) is False

    def test_government_friendly(self):
        """Test government-friendly filter."""
        filter_fn = SmartFilters.government_friendly()

        gov_friendly = JobLead(
            title="Dev",
            company="Defense Contractor",
            description="Looking for cleared professionals",
        )

        non_gov = JobLead(
            title="Dev",
            company="Startup",
            description="Fast-paced startup environment",
        )

        assert filter_fn(gov_friendly) is True
        assert filter_fn(non_gov) is False


class TestCompensationAnalyzer:
    """Tests for CompensationAnalyzer."""

    def test_extract_salary_range(self):
        """Test extracting salary ranges from text."""
        analyzer = CompensationAnalyzer()

        # Various formats
        test_cases = [
            ("Salary: $100k - $150k", 100000, 150000),
            ("$120,000 - $180,000 per year", 120000, 180000),
            ("Comp: 150K-200K", 150000, 200000),
            ("100K to 150K", 100000, 150000),
        ]

        for text, expected_min, expected_max in test_cases:
            min_sal, max_sal, _ = analyzer.extract_salary(text)
            assert min_sal == expected_min, f"Failed for: {text}"
            assert max_sal == expected_max, f"Failed for: {text}"

    def test_extract_single_salary(self):
        """Test extracting single salary values."""
        analyzer = CompensationAnalyzer()

        min_sal, max_sal, _ = analyzer.extract_salary("$150,000 per year")
        assert min_sal == 150000
        assert max_sal == 150000

    def test_no_salary_found(self):
        """Test when no salary is present."""
        analyzer = CompensationAnalyzer()

        min_sal, max_sal, _ = analyzer.extract_salary("Competitive salary")
        assert min_sal is None
        assert max_sal is None

    def test_normalize_salary(self):
        """Test normalizing salary on a lead."""
        analyzer = CompensationAnalyzer()

        lead = JobLead(
            title="Dev",
            company="Co",
            description="We offer $120k - $150k",
        )

        normalized = analyzer.normalize_salary(lead)

        assert normalized.salary_min == 120000
        assert normalized.salary_max == 150000

    def test_estimate_total_comp(self):
        """Test total compensation estimation."""
        analyzer = CompensationAnalyzer()

        lead1 = JobLead(title="Dev", company="Co", salary_max=150000)
        lead2 = JobLead(title="Dev", company="Co", salary_min=100000)
        lead3 = JobLead(title="Dev", company="Co")

        assert analyzer.estimate_total_comp(lead1) == 150000
        assert analyzer.estimate_total_comp(lead2) == 100000
        assert analyzer.estimate_total_comp(lead3) is None

    def test_rate_opportunity(self):
        """Test opportunity rating."""
        analyzer = CompensationAnalyzer()

        high_value = JobLead(
            title="Dev",
            company="Co",
            salary_max=200000,
            description="x" * 1500,
            work_location=WorkLocation.REMOTE,
            experience_level=ExperienceLevel.SENIOR,
        )

        ratings = analyzer.rate_opportunity(high_value)

        assert ratings["compensation"] == 10.0
        assert ratings["information_quality"] == 10.0
        assert ratings["remote_friendly"] == 10.0
        assert ratings["growth_potential"] == 8.0
        assert ratings["overall"] > 7.0
