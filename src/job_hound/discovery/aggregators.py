"""Discovery sources for job aggregators."""

import asyncio
from datetime import datetime
from typing import Any

import aiohttp
from bs4 import BeautifulSoup

from job_hound.core.models import JobLead, JobType, LeadSource, WorkLocation
from job_hound.discovery.base import DiscoverySource


class RemoteCoSource(DiscoverySource):
    """Discovery source for Remote.co."""

    def __init__(self):
        super().__init__("remote_co")
        self.base_url = "https://remote.co/remote-jobs/developer"

    def is_configured(self) -> bool:
        """Always available (no API key needed)."""
        return True

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Scrape Remote.co for job listings."""
        leads: list[JobLead] = []

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    self.base_url,
                    timeout=aiohttp.ClientTimeout(total=self.settings.request_timeout),
                    headers={
                        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
                        "Accept-Language": "en-US,en;q=0.5",
                    },
                ) as response:
                    if response.status != 200:
                        self.logger.error("fetch_failed", status=response.status, url=self.base_url)
                        return leads

                    html = await response.text()
                    self.logger.debug("fetch_success", content_length=len(html))

                    soup = BeautifulSoup(html, "lxml")

                    # Try multiple selectors since site structure may vary
                    job_cards = soup.find_all("a", class_="card", limit=limit)

                    if not job_cards:
                        # Try alternative selectors
                        job_cards = soup.find_all("div", class_="job-card", limit=limit)
                    if not job_cards:
                        job_cards = soup.find_all("article", limit=limit)

                    self.logger.debug("found_job_cards", count=len(job_cards))

                    for card in job_cards:
                        try:
                            lead = self._parse_card(card)
                            if lead and any(kw.lower() in lead.title.lower() for kw in keywords):
                                leads.append(lead)
                        except Exception as e:
                            self.logger.error("parse_error", error=str(e))

        except Exception as e:
            self.logger.error("discovery_failed", error=str(e), error_type=type(e).__name__)
            return leads

        return leads

    def _parse_card(self, card: Any) -> JobLead | None:
        """Parse a job card element."""
        title_elem = card.find("h3", class_="position")
        company_elem = card.find("p", class_="company")

        if not title_elem or not company_elem:
            return None

        return JobLead(
            title=title_elem.get_text(strip=True),
            company=company_elem.get_text(strip=True),
            location="Remote",
            work_location=WorkLocation.REMOTE,
            source=LeadSource.REMOTE_CO,
            source_url=card.get("href", ""),
            description="",
        )


class RemotiveSource(DiscoverySource):
    """Discovery source for Remotive API."""

    def __init__(self):
        super().__init__("remotive")
        self.api_url = "https://remotive.com/api/remote-jobs"

    def is_configured(self) -> bool:
        """Always available (public API)."""
        return True

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Fetch jobs from Remotive API."""
        leads: list[JobLead] = []
        keyword_str = " ".join(keywords)

        async with aiohttp.ClientSession() as session:
            params = {
                "search": keyword_str,
                "limit": limit,
            }

            async with session.get(
                self.api_url,
                params=params,
                timeout=aiohttp.ClientTimeout(total=self.settings.request_timeout),
            ) as response:
                if response.status != 200:
                    self.logger.error("api_error", status=response.status)
                    return leads

                data = await response.json()

                for job in data.get("jobs", []):
                    try:
                        lead = self._parse_job(job)
                        leads.append(lead)
                    except Exception as e:
                        self.logger.error("parse_error", error=str(e))

        return leads

    def _parse_job(self, job: dict[str, Any]) -> JobLead:
        """Parse Remotive job data."""
        job_type = JobType.FULL_TIME
        if "contract" in job.get("job_type", "").lower():
            job_type = JobType.CONTRACT
        elif "part" in job.get("job_type", "").lower():
            job_type = JobType.PART_TIME

        return JobLead(
            title=job.get("title", ""),
            company=job.get("company_name", ""),
            location=job.get("candidate_required_location", "Remote"),
            work_location=WorkLocation.REMOTE,
            job_type=job_type,
            description=job.get("description", ""),
            source=LeadSource.REMOTIVE,
            source_url=job.get("url", ""),
            application_url=job.get("apply_url", ""),
            posting_date=datetime.fromisoformat(job["publication_date"].replace("Z", "+00:00"))
            if job.get("publication_date")
            else None,
            technologies=job.get("tags", []),
            salary_range=job.get("salary", None),
        )


class WeWorkRemotelySource(DiscoverySource):
    """Discovery source for We Work Remotely."""

    def __init__(self):
        super().__init__("we_work_remotely")
        self.rss_url = "https://weworkremotely.com/categories/remote-programming-jobs.rss"

    def is_configured(self) -> bool:
        """Always available (RSS feed)."""
        return True

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Fetch jobs from WWR RSS feed."""
        leads: list[JobLead] = []

        async with aiohttp.ClientSession() as session:
            async with session.get(
                self.rss_url,
                timeout=aiohttp.ClientTimeout(total=self.settings.request_timeout),
            ) as response:
                if response.status != 200:
                    return leads

                xml = await response.text()
                soup = BeautifulSoup(xml, "xml")

                items = soup.find_all("item", limit=limit)

                for item in items:
                    try:
                        lead = self._parse_item(item)
                        if any(kw.lower() in lead.title.lower() for kw in keywords):
                            leads.append(lead)
                    except Exception as e:
                        self.logger.error("parse_error", error=str(e))

        return leads

    def _parse_item(self, item: Any) -> JobLead:
        """Parse RSS item."""
        title = item.find("title")
        description = item.find("description")
        link = item.find("link")
        pub_date = item.find("pubDate")

        title_text = title.get_text(strip=True) if title else ""

        # Extract company from title (format: "Company: Title")
        company = "Unknown"
        if ":" in title_text:
            parts = title_text.split(":", 1)
            company = parts[0].strip()
            title_text = parts[1].strip()

        return JobLead(
            title=title_text,
            company=company,
            location="Remote",
            work_location=WorkLocation.REMOTE,
            description=description.get_text(strip=True) if description else "",
            source=LeadSource.WE_WORK_REMOTELY,
            source_url=link.get_text(strip=True) if link else "",
            posting_date=datetime.strptime(
                pub_date.get_text(strip=True), "%a, %d %b %Y %H:%M:%S %z"
            )
            if pub_date
            else None,
        )
