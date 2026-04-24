"""Nonprofit and venture capital job discovery sources."""

import re
from datetime import datetime
from typing import Any

import aiohttp
from bs4 import BeautifulSoup

from job_hound.core.models import JobLead, JobType, LeadSource, WorkLocation
from job_hound.discovery.base import DiscoverySource


class IdealistSource(DiscoverySource):
    """Idealist.org - nonprofit job board."""

    def __init__(self):
        super().__init__("idealist")
        self.base_url = "https://www.idealist.org/en/jobs"

    def is_configured(self) -> bool:
        return True

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Search Idealist for nonprofit jobs."""
        leads: list[JobLead] = []
        keyword_str = "+".join(keywords) if keywords else "technology"

        # Idealist search params
        params = {
            "q": keyword_str,
            "location": location if location != "remote" else "",
            "remote": "true" if location == "remote" else "",
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    self.base_url,
                    params=params,
                    timeout=aiohttp.ClientTimeout(total=self.settings.request_timeout),
                    headers={
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                        "Accept": "text/html",
                    },
                ) as response:
                    if response.status != 200:
                        self.logger.error("fetch_failed", status=response.status)
                        return leads

                    html = await response.text()
                    soup = BeautifulSoup(html, "lxml")

                    # Parse job listings
                    job_cards = soup.find_all("div", class_=re.compile("job|listing"), limit=limit)

                    for card in job_cards:
                        try:
                            lead = self._parse_card(card)
                            if lead:
                                leads.append(lead)
                        except Exception as e:
                            self.logger.error("parse_error", error=str(e))

        except Exception as e:
            self.logger.error("discovery_failed", error=str(e))

        return leads

    def _parse_card(self, card: Any) -> JobLead | None:
        """Parse an Idealist job card."""
        title_elem = card.find(["h2", "h3", "a"], class_=re.compile("title"))
        org_elem = card.find(["span", "div"], class_=re.compile("organization|org|company"))

        if not title_elem:
            return None

        title = title_elem.get_text(strip=True)
        org = org_elem.get_text(strip=True) if org_elem else "Unknown Organization"

        link = title_elem.get("href", "") if title_elem.name == "a" else ""
        if not link:
            link_elem = card.find("a", href=True)
            link = link_elem.get("href", "") if link_elem else ""

        return JobLead(
            title=title,
            company=org,
            location="Remote",
            work_location=WorkLocation.REMOTE,
            source=LeadSource.NONPROFIT,
            source_url=f"https://www.idealist.org{link}" if link.startswith("/") else link,
            description="",
            job_type=JobType.FULL_TIME,
        )


class YCombinatorSource(DiscoverySource):
    """Y Combinator job board - startups."""

    def __init__(self):
        super().__init__("ycombinator")
        self.api_url = "https://www.workatastartup.com/jobs"

    def is_configured(self) -> bool:
        return True

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Search YC job board."""
        leads: list[JobLead] = []

        try:
            async with aiohttp.ClientSession() as session:
                # YC has an API or can be scraped
                params = {
                    "q": " ".join(keywords) if keywords else "",
                    "remote": "true" if location == "remote" else "",
                }

                async with session.get(
                    self.api_url,
                    params=params,
                    timeout=aiohttp.ClientTimeout(total=self.settings.request_timeout),
                    headers={
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                        "Accept": "text/html",
                    },
                ) as response:
                    if response.status != 200:
                        self.logger.error("fetch_failed", status=response.status)
                        return leads

                    html = await response.text()
                    soup = BeautifulSoup(html, "lxml")

                    # YC job listings
                    job_cards = soup.find_all("div", class_=re.compile("job|startup"), limit=limit)

                    for card in job_cards:
                        try:
                            lead = self._parse_yc_card(card)
                            if lead:
                                leads.append(lead)
                        except Exception as e:
                            self.logger.error("parse_error", error=str(e))

        except Exception as e:
            self.logger.error("discovery_failed", error=str(e))

        return leads

    def _parse_yc_card(self, card: Any) -> JobLead | None:
        """Parse YC job card."""
        title_elem = card.find(["h2", "h3", "h4"])
        company_elem = card.find(["span", "div"], class_=re.compile("company|startup"))

        if not title_elem:
            return None

        return JobLead(
            title=title_elem.get_text(strip=True),
            company=company_elem.get_text(strip=True) if company_elem else "YC Startup",
            location="Remote",
            work_location=WorkLocation.REMOTE,
            source=LeadSource.STARTUP,
            description="",
            job_type=JobType.FULL_TIME,
        )


class WellfoundSource(DiscoverySource):
    """Wellfound (formerly AngelList) - startup jobs."""

    def __init__(self):
        super().__init__("wellfound")
        self.base_url = "https://wellfound.com/jobs"

    def is_configured(self) -> bool:
        # Wellfound requires authentication for API
        return False

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Note: Wellfound requires auth, placeholder implementation."""
        self.logger.warning("wellfound_requires_auth")
        return []


class SciTechVCSource(DiscoverySource):
    """Science and technology VC-backed companies."""

    # URLs for VC portfolio job pages
    VC_JOB_BOARDS = {
        "a16z": "https://a16z.com/portfolio/jobs/",
        "bessemer": "https://www.bvp.com/jobs",
        "khosla": "https://www.khoslaventures.com/portfolio",
        "founders_fund": "https://foundersfund.com/portfolio",
    }

    # Specific sci/tech companies to track
    SCI_TECH_COMPANIES = {
        "breakthrough_energy": "https://www.breakthroughenergy.org/careers",
        "commonwealth": "https://www.commonwealthfusion.com/careers",
        "helion": "https://www.helionenergy.com/careers",
        "relativity_space": "https://www.relativityspace.com/careers",
        "space_x": "https://www.spacex.com/careers",
        "anduril": "https://www.anduril.com/careers",
        "palantir": "https://www.palantir.com/careers",
        "scale_ai": "https://scale.com/careers",
        "openai": "https://openai.com/careers",
        "anthropic": "https://www.anthropic.com/careers",
    }

    def __init__(self):
        super().__init__("scitech_vc")

    def is_configured(self) -> bool:
        return True

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Search sci/tech VC portfolio companies."""
        leads: list[JobLead] = []

        # Check a few key companies
        companies_to_check = list(self.SCI_TECH_COMPANIES.items())[:5]

        for company_name, url in companies_to_check:
            try:
                company_leads = await self._scrape_company_careers(company_name, url, keywords)
                leads.extend(company_leads)
            except Exception as e:
                self.logger.error("company_scrape_failed", company=company_name, error=str(e))

        return leads[:limit]

    async def _scrape_company_careers(
        self,
        company_name: str,
        url: str,
        keywords: list[str],
    ) -> list[JobLead]:
        """Scrape a company's careers page."""
        leads: list[JobLead] = []

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    url,
                    timeout=aiohttp.ClientTimeout(total=20),
                    headers={
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    },
                ) as response:
                    if response.status != 200:
                        return leads

                    html = await response.text()
                    soup = BeautifulSoup(html, "lxml")

                    # Look for job listings
                    job_links = soup.find_all("a", href=re.compile("job|career|position", re.I))

                    for link in job_links[:10]:  # Limit per company
                        title = link.get_text(strip=True)
                        if not title or len(title) < 5:
                            continue

                        # Check if matches keywords
                        if keywords and not any(kw.lower() in title.lower() for kw in keywords):
                            continue

                        href = link.get("href", "")
                        if href.startswith("/"):
                            # Parse domain from url
                            from urllib.parse import urlparse

                            parsed = urlparse(url)
                            href = f"{parsed.scheme}://{parsed.netloc}{href}"
                        elif not href.startswith("http"):
                            href = f"{url.rstrip('/')}/{href.lstrip('/')}"

                        lead = JobLead(
                            title=title,
                            company=company_name.replace("_", " ").title(),
                            location="Various",
                            work_location=WorkLocation.REMOTE,
                            source=LeadSource.STARTUP,
                            source_url=href,
                            description=f"Science/Tech VC-backed company: {company_name}",
                        )
                        leads.append(lead)

        except Exception as e:
            self.logger.error("scrape_error", company=company_name, error=str(e))

        return leads


class ImpactInvestingSource(DiscoverySource):
    """Impact investing and social enterprise jobs."""

    IMPACT_BOARDS = {
        "giin": "https://thegiin.org/about/careers/",  # Global Impact Investing Network
        "tonic": "https://www.tonicfund.com/",  # Tonic Fund
        "acumen": "https://acumen.org/careers/",
        "root_capital": "https://rootcapital.org/careers/",
    }

    def __init__(self):
        super().__init__("impact_investing")

    def is_configured(self) -> bool:
        return True

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Search impact investing job boards."""
        # Similar implementation to SciTechVCSource
        # Focus on organizations doing social/environmental impact
        leads: list[JobLead] = []
        self.logger.info("impact_investing_search", keywords=keywords)
        return leads


class NonprofitVCAggregator(DiscoverySource):
    """Aggregator for nonprofit and VC job sources."""

    def __init__(self):
        super().__init__("nonprofit_vc_aggregator")
        self.sources: list[DiscoverySource] = [
            IdealistSource(),
            YCombinatorSource(),
            SciTechVCSource(),
            ImpactInvestingSource(),
        ]

    def is_configured(self) -> bool:
        return True

    async def discover(
        self,
        keywords: list[str],
        location: str = "remote",
        limit: int = 50,
    ) -> list[JobLead]:
        """Aggregate jobs from nonprofit and VC sources."""
        leads: list[JobLead] = []

        # Add nonprofit-specific keywords
        nonprofit_keywords = [
            "nonprofit",
            "mission-driven",
            "social impact",
            "climate",
            "sustainability",
            "education",
        ]

        all_keywords = list(set(keywords + nonprofit_keywords))

        for source in self.sources:
            try:
                source_leads = await source.discover(
                    all_keywords, location, limit // len(self.sources)
                )
                leads.extend(source_leads)
                self.logger.info(
                    "nonprofit_vc_source_complete", source=source.name, count=len(source_leads)
                )
            except Exception as e:
                self.logger.error("nonprofit_vc_source_failed", source=source.name, error=str(e))

        return leads
