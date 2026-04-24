"""Tests for core models."""

import pytest
from datetime import datetime
from uuid import UUID

from job_hound.core.models import (
    JobLead,
    JobType,
    WorkLocation,
    ExperienceLevel,
    LeadSource,
    FilterCriteria,
)


class TestJobLead:
    """Tests for JobLead model."""

    def test_create_basic_lead(self):
        """Test creating a basic job lead."""
        lead = JobLead(
            title="Senior Python Developer",
            company="TechCorp",
            location="Remote",
        )

        assert lead.title == "Senior Python Developer"
        assert lead.company == "TechCorp"
        assert lead.work_location == WorkLocation.REMOTE
        assert isinstance(lead.id, UUID)
        assert lead.technologies == []

    def test_lead_defaults(self):
        """Test default values."""
        lead = JobLead(title="Dev", company="Co")

        assert lead.job_type == JobType.FULL_TIME
        assert lead.work_location == WorkLocation.REMOTE
        assert lead.is_remote_friendly is True
        assert lead.salary_currency == "USD"

    def test_compute_hash(self):
        """Test hash computation for deduplication."""
        lead = JobLead(
            title="Python Developer",
            company="TechCorp",
            description="Building amazing things with Python",
        )

        hash1 = lead.compute_hash()
        hash2 = lead.compute_hash()

        assert hash1 == hash2
        assert len(hash1) == 16  # xxhash hex length

    def test_ensure_list_validator(self):
        """Test that string inputs are converted to lists."""
        lead = JobLead(
            title="Dev",
            company="Co",
            technologies="python",  # String input
            requirements="3+ years experience",
        )

        assert lead.technologies == ["python"]
        assert lead.requirements == ["3+ years experience"]


class TestFilterCriteria:
    """Tests for FilterCriteria model."""

    def test_basic_matching(self):
        """Test basic filter matching."""
        criteria = FilterCriteria(
            remote_only=True,
            min_salary=100000,
        )

        matching_lead = JobLead(
            title="Senior Dev",
            company="Co",
            work_location=WorkLocation.REMOTE,
            salary_min=120000,
        )

        non_matching_lead = JobLead(
            title="Junior Dev",
            company="Co",
            work_location=WorkLocation.ONSITE,
            salary_min=80000,
        )

        assert criteria.matches(matching_lead) is True
        assert criteria.matches(non_matching_lead) is False

    def test_technology_filter(self):
        """Test technology filtering."""
        criteria = FilterCriteria(
            required_technologies=["python", "django"],
        )

        matching = JobLead(
            title="Dev",
            company="Co",
            technologies=["python", "django", "postgres"],
        )

        non_matching = JobLead(
            title="Dev",
            company="Co",
            technologies=["javascript", "react"],
        )

        assert criteria.matches(matching) is True
        assert criteria.matches(non_matching) is False

    def test_excluded_technologies(self):
        """Test excluded technology filtering."""
        criteria = FilterCriteria(
            excluded_technologies=["php"],
        )

        matching = JobLead(
            title="Dev",
            company="Co",
            technologies=["python", "django"],
        )

        non_matching = JobLead(
            title="Dev",
            company="Co",
            technologies=["php", "laravel"],
        )

        assert criteria.matches(matching) is True
        assert criteria.matches(non_matching) is False

    def test_clearance_filter(self):
        """Test clearance requirement filtering."""
        criteria = FilterCriteria(clearance_ok=False)

        no_clearance = JobLead(
            title="Dev",
            company="Co",
            security_clearance_required=False,
        )

        requires_clearance = JobLead(
            title="Dev",
            company="GovCo",
            security_clearance_required=True,
            clearance_level="TS/SCI",
        )

        assert criteria.matches(no_clearance) is True
        assert criteria.matches(requires_clearance) is False
