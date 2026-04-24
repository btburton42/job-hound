"""YAML-based feed configuration management."""

from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from job_hound.config.settings import get_settings


class FeedConfiguration(BaseModel):
    """Configuration for a job feed source."""

    name: str
    source_type: str = "rss"  # rss, api, scraper, etc.
    url: str
    enabled: bool = True

    # Filter parameters for this feed
    keywords: list[str] = Field(default_factory=list)
    excluded_keywords: list[str] = Field(default_factory=list)

    # Reliability tracking
    leads_found: int = 0
    leads_reviewed: int = 0
    pass_count: int = 0
    pass_rate: float = 0.0
    last_run: datetime | None = None

    # Custom parameters (API keys, etc.)
    parameters: dict[str, Any] = Field(default_factory=dict)

    notes: str = ""
    tags: list[str] = Field(default_factory=list)

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat() if v else None}


class FeedManager:
    """Manages job feed configurations in YAML."""

    def __init__(self):
        self.settings = get_settings()
        self.feeds_file = self.settings.data_dir / "feeds.yaml"
        self._ensure_feeds_file()

    def _ensure_feeds_file(self) -> None:
        """Ensure feeds file exists - create from template if not."""
        if not self.feeds_file.exists():
            # Create empty feeds file - user should configure
            self._save_feeds([])
            self.logger.warning("feeds_file_created_empty", path=str(self.feeds_file))

    def _load_feeds(self) -> list[FeedConfiguration]:
        """Load feeds from YAML file."""
        with open(self.feeds_file, "r") as f:
            data = yaml.safe_load(f) or []

        feeds = []
        for item in data:
            # Convert datetime strings back to datetime objects
            if item.get("last_run"):
                item["last_run"] = datetime.fromisoformat(item["last_run"])
            feeds.append(FeedConfiguration(**item))

        return feeds

    def _save_feeds(self, feeds: list[FeedConfiguration]) -> None:
        """Save feeds to YAML file."""
        data = []
        for feed in feeds:
            feed_dict = feed.model_dump()
            # Convert datetime to ISO format
            if feed_dict.get("last_run"):
                feed_dict["last_run"] = feed_dict["last_run"].isoformat()
            data.append(feed_dict)

        with open(self.feeds_file, "w") as f:
            yaml.dump(data, f, default_flow_style=False, sort_keys=False)

    def list_feeds(self, enabled_only: bool = False) -> list[FeedConfiguration]:
        """List all configured feeds."""
        feeds = self._load_feeds()
        if enabled_only:
            feeds = [f for f in feeds if f.enabled]
        return feeds

    def get_feed(self, name: str) -> FeedConfiguration | None:
        """Get a specific feed by name."""
        feeds = self._load_feeds()
        for feed in feeds:
            if feed.name == name:
                return feed
        return None

    def add_feed(
        self,
        name: str,
        url: str,
        source_type: str = "rss",
        keywords: list[str] | None = None,
    ) -> FeedConfiguration:
        """Add a new feed."""
        feeds = self._load_feeds()

        # Check for duplicates
        for feed in feeds:
            if feed.name == name:
                raise ValueError(f"Feed '{name}' already exists")

        new_feed = FeedConfiguration(
            name=name,
            source_type=source_type,
            url=url,
            keywords=keywords or [],
        )

        feeds.append(new_feed)
        self._save_feeds(feeds)
        return new_feed

    def remove_feed(self, name: str) -> bool:
        """Remove a feed by name."""
        feeds = self._load_feeds()
        original_count = len(feeds)
        feeds = [f for f in feeds if f.name != name]

        if len(feeds) == original_count:
            return False

        self._save_feeds(feeds)
        return True

    def update_feed(self, name: str, updates: dict[str, Any]) -> FeedConfiguration | None:
        """Update feed configuration."""
        feeds = self._load_feeds()

        for i, feed in enumerate(feeds):
            if feed.name == name:
                # Update fields
                for key, value in updates.items():
                    if hasattr(feed, key):
                        setattr(feed, key, value)

                feeds[i] = feed
                self._save_feeds(feeds)
                return feed

        return None

    def record_leads_found(self, feed_name: str, count: int) -> None:
        """Record that leads were found from a feed."""
        feeds = self._load_feeds()

        for feed in feeds:
            if feed.name == feed_name:
                feed.leads_found += count
                feed.last_run = datetime.utcnow()
                self._save_feeds(feeds)
                return

    def record_review(self, feed_name: str, verdict: str) -> None:
        """Record a review for a feed's lead."""
        feeds = self._load_feeds()

        for feed in feeds:
            if feed.name == feed_name:
                feed.leads_reviewed += 1
                if verdict == "pass":
                    feed.pass_count += 1
                # Recalculate pass rate
                if feed.leads_reviewed > 0:
                    feed.pass_rate = feed.pass_count / feed.leads_reviewed
                self._save_feeds(feeds)
                return

    def get_reliable_feeds(self, min_pass_rate: float = 0.3) -> list[FeedConfiguration]:
        """Get feeds with good pass rates."""
        feeds = self._load_feeds()
        reliable = []

        for feed in feeds:
            if feed.enabled and feed.leads_reviewed >= 5:
                if feed.pass_rate >= min_pass_rate:
                    reliable.append(feed)

        return reliable

    def get_feed_stats(self) -> dict[str, Any]:
        """Get statistics across all feeds."""
        feeds = self._load_feeds()

        total_leads = sum(f.leads_found for f in feeds)
        total_reviewed = sum(f.leads_reviewed for f in feeds)
        total_passes = sum(f.pass_count for f in feeds)

        avg_pass_rate = (total_passes / total_reviewed) if total_reviewed > 0 else 0

        return {
            "total_feeds": len(feeds),
            "enabled_feeds": sum(1 for f in feeds if f.enabled),
            "total_leads_found": total_leads,
            "total_reviewed": total_reviewed,
            "total_passes": total_passes,
            "average_pass_rate": avg_pass_rate,
            "top_feeds": sorted(
                [f for f in feeds if f.leads_reviewed >= 5],
                key=lambda x: x.pass_rate,
                reverse=True,
            )[:5],
        }
