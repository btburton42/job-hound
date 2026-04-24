"""Civic tech and government job discovery sources."""

import json
from datetime import datetime
from typing import Any

import aiohttp

from job_hound.core.models import JobLead, JobType, LeadSource, WorkLocation, ExperienceLevel
from job_hound.discovery.base import DiscoverySource


class USAJobsSource(DiscoverySource):
    """Discovery source for USAJobs.gov (official federal jobs)."""

    def __init__(self):
        super().__init__("usajobs")
        self.api_base = "https://data.usajobs.gov/api/search"
        # USAJobs requires an API key - using public endpoint without key has limits
        self.headers = {
            "Host": "data.usajobs.gov",
            "User-Agent": "job-hound@example.com",  # Should be user's email
            "Accept": "application/json",
        }

    def is_configured(self) -> bool:
        """Always available but works better with API key."""
        return True

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Search USAJobs for IT positions."""
        leads: list[JobLead] = []

        # Search for IT related jobs
        keyword_str = " OR ".join(keywords) if keywords else "information technology"

        params = {
            "Keyword": keyword_str,
            "PositionScheduleTypeCode": "1",  # Full-time
            "Page": 1,
            "ResultsPerPage": min(limit, 50),  # Max 50 per request
            # Remote filter
            "RemoteIndicator": "true" if location == "remote" else "false",
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    self.api_base,
                    params=params,
                    headers=self.headers,
                    timeout=aiohttp.ClientTimeout(total=self.settings.request_timeout),
                ) as response:
                    if response.status != 200:
                        self.logger.error("usajobs_api_error", status=response.status)
                        return leads

                    data = await response.json()

                    for job in data.get("SearchResult", {}).get("SearchResultItems", []):
                        try:
                            lead = self._parse_job(job)
                            if lead:
                                leads.append(lead)
                        except Exception as e:
                            self.logger.error("parse_error", error=str(e))

        except Exception as e:
            self.logger.error("discovery_failed", error=str(e))

        return leads

    def _parse_job(self, job: dict[str, Any]) -> JobLead | None:
        """Parse USAJobs job data."""
        desc = job.get("MatchedObjectDescriptor", {})

        # Get position title
        title = desc.get("PositionTitle", "")
        if not title:
            return None

        # Get organization
        org = desc.get("OrganizationName", "Federal Government")
        department = desc.get("DepartmentName", "")
        if department and department != org:
            org = f"{department} - {org}"

        # Get salary
        pay_range = desc.get("PositionRemuneration", [{}])[0]
        min_salary = None
        max_salary = None
        salary_range = None

        if pay_range:
            min_sal = pay_range.get("MinimumRange", "")
            max_sal = pay_range.get("MaximumRange", "")
            if min_sal and max_sal:
                try:
                    min_salary = int(float(min_sal))
                    max_salary = int(float(max_sal))
                    salary_range = f"${min_salary:,} - ${max_salary:,}"
                except ValueError:
                    salary_range = f"${min_sal} - ${max_sal}"

        # Get location
        locations = desc.get("PositionLocation", [])
        location_str = "Remote" if not locations else locations[0].get("City", "Various")
        is_remote = desc.get("RemoteIndicator", False)

        # Get clearance info
        requirements = desc.get("QualificationSummary", "")
        clearance_required = any(
            word in requirements.lower()
            for word in ["clearance", "secret", "top secret", "ts/sci", "confidential"]
        )

        # Parse date
        posted_date = None
        pub_date = desc.get("PublicationStartDate", "")
        if pub_date:
            try:
                posted_date = datetime.fromisoformat(pub_date.replace("Z", "+00:00"))
            except ValueError:
                pass

        # Get apply URL
        apply_uri = desc.get("ApplyURI", [{}])[0].get("URI", "")
        position_id = desc.get("PositionID", "")

        return JobLead(
            title=title,
            company=org,
            location=location_str,
            work_location=WorkLocation.REMOTE if is_remote else WorkLocation.HYBRID,
            job_type=JobType.FULL_TIME,
            description=requirements[:2000],
            salary_range=salary_range,
            salary_min=min_salary,
            salary_max=max_salary,
            source=LeadSource.GOVERNMENT,
            source_url=apply_uri or f"https://www.usajobs.gov/job/{position_id}",
            application_url=apply_uri,
            posting_date=posted_date,
            security_clearance_required=clearance_required,
            is_remote_friendly=is_remote,
        )


class LeverGreenhouseSource(DiscoverySource):
    """Base class for companies using Lever or Greenhouse job boards."""

    def __init__(self, name: str, board_url: str, company_name: str, board_type: str = "lever"):
        super().__init__(name)
        self.board_url = board_url
        self.company_name = company_name
        self.board_type = board_type

    def is_configured(self) -> bool:
        return True

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Fetch jobs from Lever or Greenhouse board."""
        leads: list[JobLead] = []

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    self.board_url,
                    timeout=aiohttp.ClientTimeout(total=self.settings.request_timeout),
                    headers={
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                        "Accept": "application/json",
                    },
                ) as response:
                    if response.status != 200:
                        self.logger.error("fetch_failed", status=response.status)
                        return leads

                    data = await response.json()

                    if self.board_type == "lever":
                        jobs = self._parse_lever_jobs(data)
                    else:
                        jobs = self._parse_greenhouse_jobs(data)

                    for job in jobs:
                        try:
                            if self._matches_keywords(job, keywords):
                                leads.append(job)
                                if len(leads) >= limit:
                                    break
                        except Exception as e:
                            self.logger.error("parse_error", error=str(e))

        except Exception as e:
            self.logger.error("discovery_failed", error=str(e))

        return leads

    def _parse_lever_jobs(self, data: dict[str, Any]) -> list[JobLead]:
        """Parse Lever job board response."""
        leads: list[JobLead] = []

        for job in data.get("jobs", []):
            try:
                lead = self._lever_job_to_lead(job)
                if lead:
                    leads.append(lead)
            except Exception as e:
                self.logger.error("lever_parse_error", error=str(e))

        return leads

    def _lever_job_to_lead(self, job: dict[str, Any]) -> JobLead | None:
        """Convert Lever job to JobLead."""
        job_id = job.get("id", "")
        title = job.get("text", "")

        if not title:
            return None

        # Get location
        location = "Remote"
        is_remote = True
        if job.get("categories", {}).get("location"):
            loc = job["categories"]["location"]
            if isinstance(loc, str):
                location = loc
                is_remote = "remote" in location.lower()
            elif isinstance(loc, list):
                location = loc[0] if loc else "Remote"
                is_remote = any("remote" in l.lower() for l in loc)

        # Get department/team
        department = job.get("categories", {}).get("department", "")
        team = job.get("categories", {}).get("team", "")

        # Build description
        description = job.get("description", "")
        if not description and job.get("lists"):
            for section in job["lists"]:
                desc_text = section.get("text", "") + "\n" + section.get("content", "")
                description += desc_text + "\n"

        # Get apply URL
        apply_url = job.get("applyUrl", "")
        if not apply_url:
            apply_url = f"https://jobs.lever.co/{self.company_name.lower()}/{job_id}"

        # Check for clearance
        clearance_required = any(
            word in description.lower()
            for word in ["clearance", "secret", "top secret", "ts/sci", "public trust"]
        )

        return JobLead(
            title=title,
            company=self.company_name,
            location=location,
            work_location=WorkLocation.REMOTE if is_remote else WorkLocation.HYBRID,
            description=description[:3000],
            source=LeadSource.GOVERNMENT,
            source_url=apply_url,
            application_url=apply_url,
            security_clearance_required=clearance_required,
            is_remote_friendly=is_remote,
            technologies=[],
        )

    def _parse_greenhouse_jobs(self, data: dict[str, Any]) -> list[JobLead]:
        """Parse Greenhouse job board response."""
        leads: list[JobLead] = []

        for job in data.get("jobs", []):
            try:
                lead = self._greenhouse_job_to_lead(job)
                if lead:
                    leads.append(lead)
            except Exception as e:
                self.logger.error("greenhouse_parse_error", error=str(e))

        return leads

    def _greenhouse_job_to_lead(self, job: dict[str, Any]) -> JobLead | None:
        """Convert Greenhouse job to JobLead."""
        title = job.get("title", "")
        if not title:
            return None

        # Get location
        location = job.get("location", {}).get("name", "Remote")
        is_remote = "remote" in location.lower()

        # Get apply URL
        job_id = job.get("id", "")
        apply_url = job.get("absolute_url", "")

        # Description
        content = job.get("content", "")
        description = ""
        if content:
            # Strip HTML
            import re

            description = re.sub(r"<[^>]+>", " ", content)

        # Check for clearance
        clearance_required = any(
            word in description.lower()
            for word in ["clearance", "secret", "top secret", "ts/sci", "public trust"]
        )

        return JobLead(
            title=title,
            company=self.company_name,
            location=location,
            work_location=WorkLocation.REMOTE if is_remote else WorkLocation.HYBRID,
            description=description[:3000],
            source=LeadSource.GOVERNMENT,
            source_url=apply_url,
            application_url=apply_url,
            security_clearance_required=clearance_required,
            is_remote_friendly=is_remote,
        )

    def _matches_keywords(self, lead: JobLead, keywords: list[str]) -> bool:
        """Check if lead matches keywords."""
        if not keywords:
            return True
        text = f"{lead.title} {lead.description}".lower()
        return any(kw.lower() in text for kw in keywords)


class USDSSource(LeverGreenhouseSource):
    """US Digital Service jobs."""

    def __init__(self):
        super().__init__(
            "usds", "https://api.lever.co/v0/postings/usds?mode=json", "US Digital Service", "lever"
        )


class TechCongressSource(LeverGreenhouseSource):
    """TechCongress fellowship jobs."""

    def __init__(self):
        super().__init__(
            "techcongress",
            "https://api.lever.co/v0/postings/techcongress?mode=json",
            "TechCongress",
            "lever",
        )


class CodeForAmericaSource(LeverGreenhouseSource):
    """Code for America jobs."""

    def __init__(self):
        super().__init__(
            "codeforamerica",
            "https://api.lever.co/v0/postings/codeforamerica?mode=json",
            "Code for America",
            "lever",
        )


class CivicTechAggregatorSource(DiscoverySource):
    """Aggregator for multiple civic tech sources."""

    CIVIC_TECH_KEYWORDS = [
        "civic tech",
        "government",
        "public sector",
        "policy",
        "transparency",
        "open data",
        "digital government",
        "public service",
        "civic technology",
        "govtech",
    ]

    def __init__(self):
        super().__init__("civic_tech_aggregator")
        self.sources: list[DiscoverySource] = [
            USDSSource(),
            TechCongressSource(),
            CodeForAmericaSource(),
            USAJobsSource(),
        ]

    def is_configured(self) -> bool:
        return True

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Aggregate jobs from all civic tech sources."""
        leads: list[JobLead] = []

        # Merge civic tech keywords with user keywords
        all_keywords = list(set(keywords + self.CIVIC_TECH_KEYWORDS))

        for source in self.sources:
            try:
                source_leads = await source.discover(
                    all_keywords, location, limit // len(self.sources)
                )
                leads.extend(source_leads)
                self.logger.info(
                    "civic_source_complete", source=source.name, count=len(source_leads)
                )
            except Exception as e:
                self.logger.error("civic_source_failed", source=source.name, error=str(e))

        return leads
