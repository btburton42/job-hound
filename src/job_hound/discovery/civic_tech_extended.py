"""Extended civic tech job discovery sources."""

import re
from typing import Any
from urllib.parse import urljoin, urlparse

import aiohttp
from bs4 import BeautifulSoup

from job_hound.core.models import JobLead, JobType, LeadSource, WorkLocation
from job_hound.discovery.base import DiscoverySource


class CivicTechJobBoardSource(DiscoverySource):
    """Generic scraper for civic tech job boards."""

    def __init__(self, name: str, url: str, selectors: dict[str, str], company: str = ""):
        super().__init__(name)
        self.url = url
        self.selectors = selectors
        self.company = company or name

    def is_configured(self) -> bool:
        return True

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Scrape job listings from HTML board."""
        leads: list[JobLead] = []

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    self.url,
                    timeout=aiohttp.ClientTimeout(total=20),
                    headers={
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                        "Accept": "text/html",
                    },
                ) as response:
                    if response.status != 200:
                        self.logger.error("fetch_failed", status=response.status, url=self.url)
                        return leads

                    html = await response.text()
                    soup = BeautifulSoup(html, "lxml")

                    # Find job containers
                    containers = soup.select(self.selectors.get("container", "tr, .job, .listing"))
                    self.logger.info("found_containers", source=self.name, count=len(containers))

                    for container in containers[:limit]:
                        try:
                            lead = self._parse_container(container)
                            if lead and self._matches_keywords(lead, keywords):
                                leads.append(lead)
                        except Exception as e:
                            self.logger.error("parse_error", error=str(e))

        except Exception as e:
            self.logger.error("discovery_failed", error=str(e), source=self.name)

        return leads

    def _parse_container(self, container: Any) -> JobLead | None:
        """Parse a job container element."""
        # Extract title
        title_elem = container.select_one(self.selectors.get("title", "h2, h3, h4, .title, a"))
        if not title_elem:
            return None

        title = title_elem.get_text(strip=True)
        if not title or len(title) < 3:
            return None

        # Extract company
        company_elem = container.select_one(
            self.selectors.get("company", ".company, .org, td:nth-child(2)")
        )
        company = company_elem.get_text(strip=True) if company_elem else self.company

        # Extract location
        location_elem = container.select_one(self.selectors.get("location", ".location, .place"))
        location = location_elem.get_text(strip=True) if location_elem else "Remote"

        # Extract link
        link_elem = container.select_one(self.selectors.get("link", "a"))
        link = ""
        if link_elem:
            link = link_elem.get("href", "")
            if link and not link.startswith("http"):
                link = urljoin(self.url, link)

        # Extract description
        desc_elem = container.select_one(
            self.selectors.get("description", ".description, .summary")
        )
        description = desc_elem.get_text(strip=True)[:500] if desc_elem else ""

        is_remote = "remote" in location.lower() or "virtual" in location.lower()

        return JobLead(
            title=title,
            company=company,
            location=location,
            work_location=WorkLocation.REMOTE if is_remote else WorkLocation.HYBRID,
            description=description,
            source=LeadSource.NONPROFIT,
            source_url=link or self.url,
            application_url=link,
            job_type=JobType.FULL_TIME,
        )

    def _matches_keywords(self, lead: JobLead, keywords: list[str]) -> bool:
        """Check if lead matches keywords."""
        if not keywords:
            return True
        text = f"{lead.title} {lead.company} {lead.description}".lower()
        return any(kw.lower() in text for kw in keywords)


class BetaNYCSource(CivicTechJobBoardSource):
    """BetaNYC civic tech jobs."""

    def __init__(self):
        super().__init__(
            name="betanyc",
            url="https://talk.beta.nyc/c/jobs",
            selectors={
                "container": "tr",
                "title": "td:nth-child(1)",
                "company": "td:nth-child(2)",
                "location": "td:nth-child(3)",
                "link": "td:nth-child(1) a",
            },
        )


class CodeForAmericaPublicInterestSource(CivicTechJobBoardSource):
    """Code for America Public Interest Tech Job Board."""

    def __init__(self):
        super().__init__(
            name="cfa_public_interest",
            url="https://jobs.codeforamerica.org/",
            selectors={
                "container": ".job-listing, [class*='job']",
                "title": "h3, h4, .job-title",
                "company": ".company-name",
                "location": ".location",
                "link": "a",
            },
        )


class CompilerCivicTechSource(CivicTechJobBoardSource):
    """Compiler Civic Tech Career Resources."""

    def __init__(self):
        super().__init__(
            name="compiler",
            url="https://compiler.io/jobs/",
            selectors={
                "container": ".job, article, .listing",
                "title": "h2, h3, .title",
                "company": ".company, .org",
                "link": "a",
            },
        )


class CoolGovTechSource(CivicTechJobBoardSource):
    """Cool Govtech Jobs."""

    def __init__(self):
        super().__init__(
            name="cool_govtech",
            url="https://billhunt.dev/jobs/",
            selectors={
                "container": ".job, .listing, article",
                "title": "h2, h3, .title",
                "company": ".company",
                "location": ".location",
                "link": "a",
            },
        )


class DesignGigsForGoodSource(CivicTechJobBoardSource):
    """Design Gigs for Good."""

    def __init__(self):
        super().__init__(
            name="design_gigs_good",
            url="https://www.designgigsforgood.org/",
            selectors={
                "container": ".job, .gig, article",
                "title": "h2, h3, .title",
                "company": ".organization",
                "link": "a",
            },
        )


class DigitalRightsSource(CivicTechJobBoardSource):
    """Digital Rights Job Board."""

    def __init__(self):
        super().__init__(
            name="digital_rights",
            url="https://www.digitalrights.community/job-board",
            selectors={
                "container": ".job, .listing, article",
                "title": "h2, h3",
                "company": ".company, .org",
                "link": "a",
            },
        )


class PublicSectorJobBoardSource(CivicTechJobBoardSource):
    """#PublicSectorJobBoard - aggregated public sector jobs (Substack)."""

    def __init__(self):
        super().__init__(
            name="public_sector_jobboard",
            url="https://publicsectorjobboard.substack.com/",
            selectors={
                "container": ".post, .newsletter, article",
                "title": "h2, h3, .title",
                "company": ".subtitle",
                "link": "a",
            },
        )


class TekaloSource(CivicTechJobBoardSource):
    """Tekalo - tech for good jobs."""

    def __init__(self):
        super().__init__(
            name="tekalo",
            url="https://www.tekalo.org/",
            selectors={
                "container": ".opportunity, .job, [class*='role']",
                "title": "h3, h4, .title",
                "company": ".org, .company",
                "link": "a",
            },
        )


class JusticeTechDownloadSource(CivicTechJobBoardSource):
    """The JusticeTech Download (Substack)."""

    def __init__(self):
        super().__init__(
            name="justicetech_download",
            url="https://justicetech.substack.com/",
            selectors={
                "container": ".post, .newsletter, article",
                "title": "h2, h3, .title",
                "company": ".subtitle",
                "link": "a",
            },
        )


class OpenGovJobsSource(CivicTechJobBoardSource):
    """OpenGovJobs - gov tech job aggregator."""

    def __init__(self):
        super().__init__(
            name="opengovjobs",
            url="http://www.opengovjobs.org/",
            selectors={
                "container": ".job, .listing",
                "title": "h3, h4, .title",
                "company": ".company, .org",
                "location": ".location",
                "link": "a",
            },
        )


class PivotToCivicSource(CivicTechJobBoardSource):
    """Pivot to Civic - entry-level civic tech jobs (Coding it Forward blog)."""

    def __init__(self):
        super().__init__(
            name="pivot_to_civic",
            url="https://blog.codingitforward.com/entry-level-civic-tech-roles-are-difficult-to-find-so-heres-what-we-re-doing-about-it-f6db6fb8611d",
            selectors={
                "container": ".job, .entry, article",
                "title": "h3, h4",
                "company": ".company",
                "link": "a",
            },
        )


class RecodingAmericaSource(CivicTechJobBoardSource):
    """Recoding America: Take Action."""

    def __init__(self):
        super().__init__(
            name="recoding_america",
            url="https://www.recodingamerica.us/take-action",
            selectors={
                "container": ".opportunity, .job",
                "title": "h3, h4",
                "company": ".org",
                "link": "a",
            },
        )


class TechToGovSource(CivicTechJobBoardSource):
    """Tech to Gov - government tech transitions."""

    def __init__(self):
        super().__init__(
            name="tech_to_gov",
            url="https://www.techtogov.org/",
            selectors={
                "container": ".job, .listing, article",
                "title": "h2, h3, .title",
                "company": ".agency, .department",
                "link": "a",
            },
        )


class TechCongressPolicySource(CivicTechJobBoardSource):
    """TechCongress Policy Opportunities for Technologists."""

    def __init__(self):
        super().__init__(
            name="techcongress_policy",
            url="https://www.techcongress.io/policy-opportunities",
            selectors={
                "container": ".opportunity, .job, .listing",
                "title": "h3, h4",
                "company": ".organization",
                "link": "a",
            },
        )


class CivicTechAirtableSource(DiscoverySource):
    """Civic Tech Companies & Organizations list on Airtable Universe."""

    def __init__(self):
        super().__init__("civic_tech_airtable")
        # Airtable Universe URL
        self.url = (
            "https://airtable.com/universe/exp8LkpapvedfTi6k/navigating-the-field-of-civic-tech"
        )

    def is_configured(self) -> bool:
        # Airtable sources require API key or special handling
        return False

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Note: Airtable embeds require special handling or API access."""
        self.logger.warning(
            "airtable_scraping_limited", note="Use Airtable API with personal access token"
        )
        return []


class ExtendedCivicTechAggregatorSource(DiscoverySource):
    """Extended aggregator for all civic tech sources."""

    def __init__(self):
        super().__init__("extended_civic_tech")
        self.sources: list[DiscoverySource] = [
            BetaNYCSource(),
            CodeForAmericaPublicInterestSource(),
            CompilerCivicTechSource(),
            CoolGovTechSource(),
            DesignGigsForGoodSource(),
            DigitalRightsSource(),
            PublicSectorJobBoardSource(),
            TekaloSource(),
            JusticeTechDownloadSource(),
            OpenGovJobsSource(),
            PivotToCivicSource(),
            RecodingAmericaSource(),
            TechToGovSource(),
            TechCongressPolicySource(),
            # Airtable source disabled by default
            # CivicTechAirtableSource(),
        ]

    def is_configured(self) -> bool:
        return True

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Aggregate jobs from extended civic tech sources."""
        leads: list[JobLead] = []
        per_source_limit = max(1, limit // len(self.sources))

        for source in self.sources:
            try:
                source_leads = await source.discover(keywords, location, per_source_limit)
                leads.extend(source_leads)
                self.logger.info(
                    "extended_civic_source_complete", source=source.name, count=len(source_leads)
                )
            except Exception as e:
                self.logger.error("extended_civic_source_failed", source=source.name, error=str(e))

        return leads[:limit]
