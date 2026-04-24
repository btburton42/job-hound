"""Base classes for job discovery sources."""

from abc import ABC, abstractmethod
from typing import Any

import structlog

from job_hound.core.models import JobLead, PipelineContext
from job_hound.config.settings import Settings, get_settings

logger = structlog.get_logger()


class DiscoverySource(ABC):
    """Abstract base class for job discovery sources."""

    def __init__(self, name: str, settings: Settings | None = None):
        self.name = name
        self.settings = settings or get_settings()
        self.logger = structlog.get_logger().bind(source=name)

    @abstractmethod
    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Discover job leads from this source."""
        ...

    @abstractmethod
    def is_configured(self) -> bool:
        """Check if this source is properly configured."""
        ...

    def normalize_lead(self, raw_data: dict[str, Any]) -> JobLead | None:
        """Normalize raw data to a JobLead. Override in subclasses."""
        return None


class DiscoveryManager:
    """Manager for multiple discovery sources."""

    def __init__(self):
        self.sources: dict[str, DiscoverySource] = {}
        self.logger = structlog.get_logger()

    def register(self, source: DiscoverySource) -> None:
        """Register a discovery source."""
        self.sources[source.name] = source
        self.logger.info("source_registered", source=source.name)

    def unregister(self, name: str) -> None:
        """Unregister a discovery source."""
        if name in self.sources:
            del self.sources[name]
            self.logger.info("source_unregistered", source=name)

    def get_configured_sources(self) -> list[DiscoverySource]:
        """Get all properly configured sources."""
        return [s for s in self.sources.values() if s.is_configured()]

    async def discover_all(
        self,
        keywords: list[str],
        location: str = "remote",
        limit_per_source: int = 50,
    ) -> list[JobLead]:
        """Discover jobs from all configured sources."""
        all_leads: list[JobLead] = []
        configured = self.get_configured_sources()

        self.logger.info(
            "starting_discovery",
            source_count=len(configured),
            keywords=keywords,
        )

        for source in configured:
            try:
                leads = await source.discover(keywords, location, limit_per_source)
                self.logger.info(
                    "discovery_complete",
                    source=source.name,
                    leads_found=len(leads),
                )
                all_leads.extend(leads)
            except Exception as e:
                self.logger.error("discovery_failed", source=source.name, error=str(e))

        return all_leads
