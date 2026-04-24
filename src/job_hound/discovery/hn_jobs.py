"""Hacker News "Who is Hiring?" discovery."""

import re
from datetime import datetime
from typing import Any

import aiohttp

from job_hound.core.models import JobLead, JobType, LeadSource, WorkLocation
from job_hound.discovery.base import DiscoverySource


class HackerNewsJobsSource(DiscoverySource):
    """Discovery source for Hacker News monthly hiring threads."""

    def __init__(self):
        super().__init__("hacker_news")
        self.api_base = "https://hacker-news.firebaseio.com/v0"
        self.who_is_hiring_pattern = re.compile(r"who.*hiring", re.IGNORECASE)

    def is_configured(self) -> bool:
        """Always available (public API)."""
        return True

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 100,
    ) -> list[JobLead]:
        """Discover jobs from HN hiring threads."""
        leads: list[JobLead] = []

        # Find the latest "Who is Hiring?" thread
        thread_id = await self._find_latest_hiring_thread()
        if not thread_id:
            self.logger.warning("no_hiring_thread_found")
            return leads

        self.logger.info("found_hiring_thread", thread_id=thread_id)

        # Fetch all comments from the thread
        comments = await self._fetch_thread_comments(thread_id)

        # Parse each comment for job postings
        for comment in comments[:limit]:
            try:
                lead = self._parse_comment(comment)
                if lead and self._matches_keywords(lead, keywords):
                    leads.append(lead)
            except Exception as e:
                self.logger.error("parse_error", error=str(e))

        return leads

    async def _find_latest_hiring_thread(self) -> int | None:
        """Find the latest 'Who is Hiring?' thread ID."""
        async with aiohttp.ClientSession() as session:
            # Get top stories
            async with session.get(f"{self.api_base}/topstories.json") as response:
                story_ids = await response.json()

            # Check each story for the hiring pattern
            for story_id in story_ids[:50]:
                async with session.get(f"{self.api_base}/item/{story_id}.json") as response:
                    story = await response.json()
                    if story and self.who_is_hiring_pattern.search(story.get("title", "")):
                        return story_id

        return None

    async def _fetch_thread_comments(self, thread_id: int) -> list[dict[str, Any]]:
        """Fetch all comments from a thread."""
        comments: list[dict[str, Any]] = []

        async with aiohttp.ClientSession() as session:
            async with session.get(f"{self.api_base}/item/{thread_id}.json") as response:
                thread = await response.json()

            if not thread or "kids" not in thread:
                return comments

            # Fetch top-level comments
            for kid_id in thread.get("kids", [])[:200]:  # Limit to first 200
                async with session.get(f"{self.api_base}/item/{kid_id}.json") as response:
                    comment = await response.json()
                    if comment and not comment.get("deleted"):
                        comments.append(comment)

        return comments

    def _parse_comment(self, comment: dict[str, Any]) -> JobLead | None:
        """Parse a HN comment for job information."""
        text = comment.get("text", "")
        if not text:
            return None

        # Basic extraction - look for company name at start
        lines = text.split("|")
        if len(lines) < 2:
            return None

        company = lines[0].strip()
        # Clean HTML from company name
        company = re.sub(r"<[^>]+>", "", company)

        # Look for remote indicators
        is_remote = any(
            indicator in text.lower() for indicator in ["remote", "anywhere", "distributed", "wfh"]
        )

        # Extract technologies
        tech_patterns = [
            r"\b(Python|JavaScript|TypeScript|Go|Rust|Java|C\+\+|Ruby|Elixir|Scala|Kotlin)\b",
            r"\b(React|Vue|Angular|Svelte|Node\.js|Django|Flask|Rails|Spring)\b",
            r"\b(AWS|GCP|Azure|Docker|Kubernetes|Terraform|PostgreSQL|Redis)\b",
        ]

        technologies: list[str] = []
        for pattern in tech_patterns:
            matches = re.findall(pattern, text, re.IGNORECASE)
            technologies.extend(matches)

        return JobLead(
            title="Software Engineer",  # Generic, could be refined
            company=company[:100],
            location="Remote" if is_remote else "",
            work_location=WorkLocation.REMOTE if is_remote else WorkLocation.ONSITE,
            description=text[:2000],
            source=LeadSource.HACKER_NEWS,
            source_url=f"https://news.ycombinator.com/item?id={comment.get('id')}",
            technologies=list(set(technologies)),
            posting_date=datetime.fromtimestamp(comment.get("time", 0)),
        )

    def _matches_keywords(self, lead: JobLead, keywords: list[str]) -> bool:
        """Check if lead matches keywords."""
        if not keywords:
            return True

        text = f"{lead.title} {lead.company} {lead.description}".lower()
        return any(kw.lower() in text for kw in keywords)
