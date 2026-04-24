"""Tests for deduplication engine."""

import pytest

from job_hound.core.models import JobLead
from job_hound.processing.deduplication import (
    DeduplicationEngine,
    CrossSourceDeduplicator,
)


class TestDeduplicationEngine:
    """Tests for DeduplicationEngine."""

    def test_detect_exact_duplicate(self):
        """Test detecting exact duplicates."""
        engine = DeduplicationEngine()

        lead1 = JobLead(
            title="Senior Python Developer",
            company="TechCorp",
            description="Building things with Python",
        )

        lead2 = JobLead(
            title="Senior Python Developer",
            company="TechCorp",
            description="Building things with Python",
        )

        # First lead is not a duplicate
        assert engine.is_duplicate(lead1) is False
        # Second lead is a duplicate
        assert engine.is_duplicate(lead2) is True

    def test_deduplicate_list(self):
        """Test deduplicating a list of leads."""
        engine = DeduplicationEngine()

        leads = [
            JobLead(title="Dev", company="Co1", description="Desc"),
            JobLead(title="Dev", company="Co1", description="Desc"),  # Duplicate
            JobLead(title="Dev2", company="Co2", description="Desc2"),
            JobLead(title="Dev", company="Co1", description="Desc"),  # Duplicate
        ]

        unique, dup_count = engine.deduplicate(leads)

        assert len(unique) == 2
        assert dup_count == 2

    def test_url_based_dedup(self):
        """Test deduplication using source URL."""
        engine = DeduplicationEngine()

        lead1 = JobLead(
            title="Dev",
            company="Co",
            source_url="https://example.com/job/123",
        )

        lead2 = JobLead(
            title="Different Title",
            company="Different Co",
            source_url="https://example.com/job/123",  # Same URL
        )

        assert engine.is_duplicate(lead1) is False
        assert engine.is_duplicate(lead2) is True

    def test_hash_assignment(self):
        """Test that hash is assigned to leads."""
        engine = DeduplicationEngine()

        lead = JobLead(title="Dev", company="Co", description="Desc")
        assert lead.hash_id is None

        engine.deduplicate([lead])

        assert lead.hash_id is not None
        assert len(lead.hash_id) == 16


class TestCrossSourceDeduplicator:
    """Tests for CrossSourceDeduplicator."""

    def test_merge_sources(self):
        """Test merging leads from multiple sources."""
        dedup = CrossSourceDeduplicator()

        leads_by_source = {
            "remotive": [
                JobLead(title="Python Dev", company="Co", description="Desc" * 100),
            ],
            "linkedin": [
                JobLead(title="Python Dev", company="Co", description="Desc" * 100),
                JobLead(title="Java Dev", company="Other", description="Java desc"),
            ],
        }

        result = dedup.process(leads_by_source)

        # Should have 2 unique leads (one duplicate removed)
        assert len(result) == 2

    def test_quality_preference(self):
        """Test that higher quality lead is kept for identical leads."""
        dedup = CrossSourceDeduplicator()

        leads_by_source = {
            "source1": [
                JobLead(
                    title="Dev",
                    company="Co",
                    description="Same description for both leads",
                    salary_range="$100k",
                    technologies=["python"],
                ),
            ],
            "source2": [
                JobLead(
                    title="Dev",
                    company="Co",
                    description="Same description for both leads",
                    salary_range="$100k",
                    technologies=["python", "django", "postgres"],
                ),
            ],
        }

        result = dedup.process(leads_by_source)

        assert len(result) == 1
        # Should keep the one with more technologies (higher quality)
        assert len(result[0].technologies) == 3
