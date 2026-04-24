"""Core pipeline framework for job lead processing."""

import asyncio
from abc import ABC, abstractmethod
from typing import Any, Callable

import structlog

from job_hound.core.models import JobLead, PipelineContext, PipelineStage as PipelineStageEnum

logger = structlog.get_logger()


class PipelineStage(ABC):
    """Abstract base class for pipeline stages."""

    def __init__(self, name: str, enabled: bool = True):
        self.name = name
        self.enabled = enabled
        self.logger = structlog.get_logger().bind(stage=name)

    @abstractmethod
    async def execute(self, context: PipelineContext) -> PipelineContext:
        """Execute the pipeline stage."""
        ...

    async def pre_execute(self, context: PipelineContext) -> PipelineContext:
        """Hook called before execution."""
        context.current_stage = self.name
        self.logger.info("stage_started", run_id=str(context.run_id))
        return context

    async def post_execute(self, context: PipelineContext) -> PipelineContext:
        """Hook called after execution."""
        self.logger.info(
            "stage_completed",
            run_id=str(context.run_id),
            lead_count=len(context.leads),
        )
        return context

    async def run(self, context: PipelineContext) -> PipelineContext:
        """Run the stage with pre/post hooks."""
        if not self.enabled:
            self.logger.info("stage_skipped", reason="disabled")
            return context

        try:
            context = await self.pre_execute(context)
            context = await self.execute(context)
            context = await self.post_execute(context)
        except Exception as e:
            self.logger.error("stage_failed", error=str(e))
            context.add_error(self.name, e)
            raise

        return context


class Pipeline:
    """Main pipeline orchestrator."""

    def __init__(self, name: str = "default"):
        self.name = name
        self.stages: list[PipelineStage] = []
        self.logger = structlog.get_logger().bind(pipeline=name)
        self._middleware: list[Callable[[PipelineContext], PipelineContext]] = []

    def add_stage(self, stage: PipelineStage) -> "Pipeline":
        """Add a stage to the pipeline."""
        self.stages.append(stage)
        return self

    def add_middleware(
        self, middleware: Callable[[PipelineContext], PipelineContext]
    ) -> "Pipeline":
        """Add middleware to the pipeline."""
        self._middleware.append(middleware)
        return self

    async def execute(self, context: PipelineContext | None = None) -> PipelineContext:
        """Execute all pipeline stages."""
        context = context or PipelineContext()
        self.logger.info(
            "pipeline_started",
            run_id=str(context.run_id),
            stage_count=len(self.stages),
        )

        try:
            for stage in self.stages:
                context = await stage.run(context)

                # Apply middleware
                for mw in self._middleware:
                    context = mw(context)

            self.logger.info(
                "pipeline_completed",
                run_id=str(context.run_id),
                total_leads=len(context.leads),
                filtered_leads=len(context.filtered_leads),
                error_count=len(context.errors),
            )
        except Exception:
            self.logger.error("pipeline_failed")
            raise

        return context

    def run_sync(self, context: PipelineContext | None = None) -> PipelineContext:
        """Synchronous wrapper for execute."""
        return asyncio.run(self.execute(context))


class DiscoveryStage(PipelineStage):
    """Base class for discovery stages."""

    def __init__(self, name: str, enabled: bool = True):
        super().__init__(f"discovery.{name}", enabled)


class ProcessingStage(PipelineStage):
    """Base class for processing stages."""

    def __init__(self, name: str, enabled: bool = True):
        super().__init__(f"processing.{name}", enabled)


class ExportStage(PipelineStage):
    """Base class for export stages."""

    def __init__(self, name: str, enabled: bool = True):
        super().__init__(f"export.{name}", enabled)


class BatchProcessor:
    """Helper for batch processing leads."""

    def __init__(self, batch_size: int = 10, concurrency: int = 5):
        self.batch_size = batch_size
        self.concurrency = concurrency
        self.logger = structlog.get_logger()

    async def process(
        self,
        leads: list[JobLead],
        processor: Callable[[JobLead], JobLead],
    ) -> list[JobLead]:
        """Process leads in batches with concurrency control."""
        semaphore = asyncio.Semaphore(self.concurrency)
        results: list[JobLead] = []

        async def process_one(lead: JobLead) -> JobLead:
            async with semaphore:
                try:
                    return await asyncio.to_thread(processor, lead)
                except Exception as e:
                    self.logger.error("batch_process_error", lead_id=str(lead.id), error=str(e))
                    return lead

        batches = [leads[i : i + self.batch_size] for i in range(0, len(leads), self.batch_size)]

        for batch_idx, batch in enumerate(batches):
            self.logger.info("processing_batch", batch=batch_idx + 1, total=len(batches))
            tasks = [process_one(lead) for lead in batch]
            batch_results = await asyncio.gather(*tasks, return_exceptions=True)

            for result in batch_results:
                if isinstance(result, Exception):
                    self.logger.error("batch_item_failed", error=str(result))
                else:
                    results.append(result)

        return results
