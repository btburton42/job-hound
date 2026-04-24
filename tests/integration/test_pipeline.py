"""Integration tests for the full pipeline."""

import pytest
from datetime import datetime

from job_hound.core.models import JobLead, PipelineContext, FilterCriteria, LeadSource
from job_hound.core.pipeline import Pipeline, DiscoveryStage
from job_hound.processing.deduplication import DeduplicationEngine
from job_hound.processing.filters import FilterEngine


class MockDiscoveryStage(DiscoveryStage):
    """Mock discovery stage for testing."""

    def __init__(self, leads_to_return: list[JobLead]):
        super().__init__("mock")
        self.leads_to_return = leads_to_return

    async def execute(self, context: PipelineContext) -> PipelineContext:
        context.leads.extend(self.leads_to_return)
        return context

    def is_configured(self) -> bool:
        return True


@pytest.mark.asyncio
async def test_full_pipeline():
    """Test running the complete pipeline."""

    # Create mock leads
    leads = [
        JobLead(
            title="Senior Python Developer",
            company="TechCorp",
            description="Python Django role" * 50,
            salary_min=150000,
            source=LeadSource.REMOTIVE,
        ),
        JobLead(
            title="Python Developer",
            company="TechCorp",
            description="Python Django role" * 50,  # Duplicate
            source=LeadSource.REMOTIVE,
        ),
        JobLead(
            title="JavaScript Developer",
            company="WebCo",
            description="React role" * 50,
            salary_min=120000,
            source=LeadSource.REMOTE_CO,
        ),
    ]

    # Build pipeline
    pipeline = Pipeline("test")

    # Add discovery
    pipeline.add_stage(MockDiscoveryStage(leads))

    # Add processing stage
    class DeduplicationStage(DiscoveryStage):
        async def execute(self, context: PipelineContext) -> PipelineContext:
            engine = DeduplicationEngine()
            unique, count = engine.deduplicate(context.leads)
            context.leads = unique
            context.deduplicated_count = count
            return context

    pipeline.add_stage(DeduplicationStage("dedup"))

    # Add filtering stage
    class FilterStage(DiscoveryStage):
        async def execute(self, context: PipelineContext) -> PipelineContext:
            criteria = FilterCriteria(
                min_salary=130000,
                remote_only=True,
            )
            engine = FilterEngine()
            matching, _ = engine.filter_leads(context.leads, criteria)
            context.filtered_leads = matching
            return context

    pipeline.add_stage(FilterStage("filter"))

    # Run pipeline
    context = PipelineContext()
    result = await pipeline.execute(context)

    # Verify results
    assert len(result.leads) == 2  # One duplicate removed
    assert result.deduplicated_count == 1
    assert len(result.filtered_leads) == 1  # Only one meets salary criteria
    assert result.filtered_leads[0].title == "Senior Python Developer"


@pytest.mark.asyncio
async def test_pipeline_error_handling():
    """Test pipeline handles errors gracefully."""

    class FailingStage(DiscoveryStage):
        async def execute(self, context: PipelineContext) -> PipelineContext:
            raise ValueError("Test error")

    pipeline = Pipeline("test")
    pipeline.add_stage(FailingStage("failing"))

    context = PipelineContext()

    with pytest.raises(ValueError):
        await pipeline.execute(context)

    # Error should be recorded in context
    assert len(context.errors) == 1
    assert context.errors[0]["type"] == "ValueError"
