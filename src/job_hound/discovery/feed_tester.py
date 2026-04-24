"""Feed testing and debugging tool for job board discovery."""

import json
from typing import Any
from urllib.parse import urljoin, urlparse

import aiohttp
import structlog
from bs4 import BeautifulSoup
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

logger = structlog.get_logger()
console = Console()


class FeedTester:
    """Test and debug job feed ingestion."""

    # Known civic tech job board URLs and their patterns
    # Source: https://github.com/billhunt/civictech-jobs-feeds
    KNOWN_CIVIC_TECH_FEEDS = {
        "betanyc": {
            "url": "https://talk.beta.nyc/c/jobs",
            "type": "html",
            "selector": "tr",
            "parser": "CivicTechJobBoardSource",
            "description": "BetaNYC civic tech community jobs board",
        },
        "cfa_public_interest": {
            "url": "https://jobs.codeforamerica.org/",
            "type": "lever",
            "parser": "LeverGreenhouseSource",
            "description": "Code for America Public Interest Tech Job Board",
        },
        "compiler": {
            "url": "https://docs.google.com/document/d/1IEiM_J94pa6iqzQOwKRep_kcjlkKCzXzSE2ujw8X6hc/edit",
            "type": "google_doc",
            "parser": "Manual",
            "description": "Compiler Civic Tech Career Resources (Google Doc)",
        },
        "cool_govtech": {
            "url": "https://billhunt.dev/jobs/",
            "type": "html",
            "parser": "CivicTechJobBoardSource",
            "description": "Cool Govtech Jobs by Bill Hunt",
        },
        "design_gigs_good": {
            "url": "https://www.designgigsforgood.org/",
            "type": "html",
            "parser": "CivicTechJobBoardSource",
            "description": "Design Gigs for Good",
        },
        "digital_rights": {
            "url": "https://www.digitalrights.community/job-board",
            "type": "html",
            "parser": "CivicTechJobBoardSource",
            "description": "Digital Rights Job Board",
        },
        "idealist": {
            "url": "https://www.idealist.org/",
            "type": "html",
            "parser": "IdealistSource",
            "description": "Idealist nonprofit jobs",
        },
        "public_sector_jobboard": {
            "url": "https://publicsectorjobboard.substack.com/",
            "type": "substack",
            "parser": "RSS",
            "description": "#PublicSectorJobBoard on Substack",
        },
        "techcongress_policy": {
            "url": "https://www.techcongress.io/policy-opportunities",
            "type": "lever",
            "parser": "LeverGreenhouseSource",
            "description": "TechCongress Policy Opportunities for Technologists",
        },
        "tekalo": {
            "url": "https://www.tekalo.org/",
            "type": "html",
            "parser": "CivicTechJobBoardSource",
            "description": "Tekalo - tech for good jobs",
        },
        "justicetech_download": {
            "url": "https://justicetech.substack.com/",
            "type": "substack",
            "parser": "RSS",
            "description": "The JusticeTech Download on Substack",
        },
        "opengovjobs": {
            "url": "http://www.opengovjobs.org/",
            "type": "html",
            "parser": "CivicTechJobBoardSource",
            "description": "OpenGovJobs",
        },
        "pivot_to_civic": {
            "url": "https://blog.codingitforward.com/entry-level-civic-tech-roles-are-difficult-to-find-so-heres-what-we-re-doing-about-it-f6db6fb8611d",
            "type": "blog",
            "parser": "Manual",
            "description": "Pivot to Civic - entry-level civic tech jobs (Coding it Forward blog)",
        },
        "recoding_america": {
            "url": "https://www.recodingamerica.us/take-action",
            "type": "html",
            "parser": "CivicTechJobBoardSource",
            "description": "Recoding America: Take Action",
        },
        "tech_to_gov": {
            "url": "https://www.techtogov.org/",
            "type": "html",
            "parser": "CivicTechJobBoardSource",
            "description": "Tech to Gov",
        },
        "civic_tech_airtable": {
            "url": "https://airtable.com/universe/exp8LkpapvedfTi6k/navigating-the-field-of-civic-tech",
            "type": "airtable",
            "parser": "AirtableAPI",
            "description": "Civic Tech Companies & Organizations list on Airtable Universe",
        },
    }

    def __init__(self):
        self.logger = structlog.get_logger()
        self.results: dict[str, Any] = {}

    async def test_feed(
        self,
        url: str,
        source_type: str = "auto",
        custom_headers: dict | None = None,
    ) -> dict[str, Any]:
        """Test a job feed URL with step-by-step debugging."""
        console.print(Panel(f"[bold cyan]Testing Feed: {url}[/bold cyan]", border_style="cyan"))

        self.results = {
            "url": url,
            "source_type": source_type,
            "steps": [],
            "success": False,
            "jobs_found": 0,
            "recommendation": None,
        }

        # Step 1: URL validation
        await self._step_validate_url(url)

        # Step 1.5: Check known feeds
        known_feed = self._check_known_feed(url)
        if known_feed:
            self._log_step(
                "Known Feed Check",
                "INFO",
                f"Matched: {known_feed['description']} (Type: {known_feed['type']})",
            )
            self.results["known_feed"] = known_feed

        # Step 2: Fetch content
        content = await self._step_fetch(url, custom_headers)
        if not content:
            return self.results

        # Step 3: Detect content type
        content_type = self._step_detect_type(content)

        # Step 4: Parse based on type
        if content_type == "json":
            await self._step_parse_json(content, url)
        elif content_type == "rss":
            await self._step_parse_rss(content)
        elif content_type == "html":
            await self._step_parse_html(content, url)

        # Step 5: Generate recommendation
        self._step_generate_recommendation()

        return self.results

    def _check_known_feed(self, url: str) -> dict | None:
        """Check if URL matches a known civic tech feed."""
        for name, config in self.KNOWN_CIVIC_TECH_FEEDS.items():
            if config["url"] in url or url in config["url"]:
                return config
        return None

    async def _step_validate_url(self, url: str) -> None:
        """Step 1: Validate URL format."""
        console.print("\n[bold]Step 1: URL Validation[/bold]")

        try:
            parsed = urlparse(url)
            if not all([parsed.scheme, parsed.netloc]):
                self._log_step(
                    "URL Validation", "FAIL", "Invalid URL format - missing scheme or domain"
                )
                return

            self._log_step(
                "URL Validation", "PASS", f"Valid URL: {parsed.scheme}://{parsed.netloc}"
            )
            self.results["parsed_url"] = parsed

        except Exception as e:
            self._log_step("URL Validation", "FAIL", str(e))

    async def _step_fetch(
        self,
        url: str,
        custom_headers: dict | None = None,
    ) -> str | None:
        """Step 2: Fetch content from URL."""
        console.print("\n[bold]Step 2: Fetch Content[/bold]")

        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
            **(custom_headers or {}),
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    url,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=30),
                    allow_redirects=True,
                ) as response:
                    self.results["status_code"] = response.status
                    self.results["content_type"] = response.headers.get("Content-Type", "unknown")

                    if response.status == 200:
                        content = await response.text()
                        self.results["content_length"] = len(content)
                        self._log_step(
                            "Fetch", "PASS", f"Status {response.status}, {len(content)} bytes"
                        )
                        return content
                    elif response.status == 403:
                        self._log_step(
                            "Fetch",
                            "FAIL",
                            f"Status {response.status} - Access Denied (try adding referer header)",
                        )
                    elif response.status == 404:
                        self._log_step("Fetch", "FAIL", f"Status {response.status} - Not Found")
                    else:
                        self._log_step("Fetch", "FAIL", f"Status {response.status}")

        except aiohttp.ClientError as e:
            self._log_step("Fetch", "FAIL", f"Connection error: {e}")
        except Exception as e:
            self._log_step("Fetch", "FAIL", f"Error: {e}")

        return None

    def _step_detect_type(self, content: str) -> str:
        """Step 3: Detect content type."""
        console.print("\n[bold]Step 3: Detect Content Type[/bold]")

        content_lower = content[:500].lower()

        # Check for JSON
        if content.strip().startswith(("{", "[")):
            try:
                json.loads(content[:10000])  # Try parsing first 10KB
                self._log_step("Type Detection", "PASS", "JSON detected")
                return "json"
            except json.JSONDecodeError:
                pass

        # Check for RSS/Atom
        if any(marker in content_lower for marker in ["<rss", "<feed", "<?xml"]):
            if "<item" in content_lower or "<entry" in content_lower:
                self._log_step("Type Detection", "PASS", "RSS/Atom feed detected")
                return "rss"

        # Check for common job board indicators
        if any(
            marker in content_lower
            for marker in [
                "jobs-lever",
                "lever.co",  # Lever
                "boards.greenhouse.io",
                "greenhouse.io",  # Greenhouse
                "workday",  # Workday
                "jobvite",  # Jobvite
                "smartrecruiters",  # SmartRecruiters
            ]
        ):
            self._log_step("Type Detection", "PASS", "Known job board HTML detected")
            return "html"

        # Default to HTML
        if "<html" in content_lower or "<!doctype" in content_lower:
            self._log_step("Type Detection", "PASS", "HTML detected")
            return "html"

        self._log_step("Type Detection", "WARN", "Unknown content type, treating as HTML")
        return "html"

    async def _step_parse_json(self, content: str, base_url: str) -> None:
        """Step 4a: Parse JSON content."""
        console.print("\n[bold]Step 4: Parse JSON Structure[/bold]")

        try:
            data = json.loads(content)

            # Detect JSON structure
            structure = self._analyze_json_structure(data)
            self._log_step("JSON Analysis", "INFO", f"Structure: {structure['type']}")

            if structure["type"] == "lever":
                jobs = self._parse_lever_json(data)
                self._log_step("Parser", "PASS", f"Lever format: {len(jobs)} jobs found")
            elif structure["type"] == "greenhouse":
                jobs = self._parse_greenhouse_json(data)
                self._log_step("Parser", "PASS", f"Greenhouse format: {len(jobs)} jobs found")
            elif structure["type"] == "list":
                jobs = self._parse_generic_json_list(data, base_url)
                self._log_step("Parser", "PASS", f"Generic list: {len(jobs)} jobs found")
            else:
                jobs = []
                self._log_step("Parser", "WARN", f"Unknown JSON structure - manual parser needed")
                self._show_json_sample(data)

            self.results["jobs_found"] = len(jobs)
            if jobs:
                self.results["sample_job"] = jobs[0]
                self.results["success"] = True

        except Exception as e:
            self._log_step("JSON Parse", "FAIL", str(e))

    async def _step_parse_rss(self, content: str) -> None:
        """Step 4b: Parse RSS content."""
        console.print("\n[bold]Step 4: Parse RSS Feed[/bold]")

        try:
            soup = BeautifulSoup(content, "xml")
            items = soup.find_all("item") or soup.find_all("entry")

            self._log_step("RSS Parse", "PASS", f"Found {len(items)} items")

            jobs = []
            for item in items[:5]:  # Parse first 5 as sample
                try:
                    title = item.find("title")
                    link = item.find("link")
                    desc = item.find("description") or item.find("summary")

                    job = {
                        "title": title.get_text(strip=True) if title else "Unknown",
                        "url": link.get_text(strip=True) if link else "",
                        "description": desc.get_text(strip=True)[:200] if desc else "",
                    }
                    jobs.append(job)
                except Exception as e:
                    self.logger.error("rss_item_parse_error", error=str(e))

            self.results["jobs_found"] = len(items)
            if jobs:
                self.results["sample_job"] = jobs[0]
                self.results["success"] = True

        except Exception as e:
            self._log_step("RSS Parse", "FAIL", str(e))

    async def _step_parse_html(self, content: str, url: str) -> None:
        """Step 4c: Parse HTML content."""
        console.print("\n[bold]Step 4: Parse HTML Structure[/bold]")

        soup = BeautifulSoup(content, "lxml")

        # Look for common job listing patterns
        selectors = [
            # Lever
            ("div.posting", "Lever"),
            ("a[class*='posting']", "Lever"),
            # Greenhouse
            ("div.opening", "Greenhouse"),
            ("a[class*='opening']", "Greenhouse"),
            # Workday
            ("div[data-automation-id='jobListing']", "Workday"),
            # Generic
            ("div.job", "Generic div.job"),
            ("li.job", "Generic li.job"),
            ("article.job", "Generic article.job"),
            ("[class*='job-listing']", "Generic job-listing class"),
            ("[class*='career']", "Generic career class"),
        ]

        found_selectors = []
        for selector, name in selectors:
            try:
                elements = soup.select(selector)
                if elements:
                    found_selectors.append((selector, name, len(elements)))
                    self._log_step(
                        "HTML Analysis",
                        "INFO",
                        f"Found {len(elements)} elements matching '{name}' ({selector})",
                    )
            except Exception:
                pass

        if not found_selectors:
            self._log_step("HTML Analysis", "WARN", "No common job selectors found")
            self._show_html_structure(soup)
        else:
            best_selector = max(found_selectors, key=lambda x: x[2])
            self.results["recommended_selector"] = best_selector[0]
            self.results["board_type"] = best_selector[1]
            self.results["jobs_found"] = best_selector[2]

            # Try to extract sample job
            sample = self._extract_sample_job_html(soup, best_selector[0])
            if sample:
                self.results["sample_job"] = sample
                self.results["success"] = True

    def _step_generate_recommendation(self) -> None:
        """Step 5: Generate implementation recommendation."""
        console.print("\n[bold]Step 5: Recommendation[/bold]")

        if not self.results.get("success"):
            self.results["recommendation"] = {
                "type": "manual",
                "message": "Automatic detection failed. Inspect the HTML/JSON manually.",
                "next_steps": [
                    "1. View the source with: curl -s URL | less",
                    "2. Look for job listing patterns (class names, structure)",
                    "3. Create a custom parser in discovery/ module",
                ],
            }
            self._log_step("Recommendation", "MANUAL", "Custom parser needed")
            return

        source_type = self.results.get("board_type", "unknown")
        selector = self.results.get("recommended_selector")

        if source_type == "Lever":
            code = f'''class CustomSource(LeverGreenhouseSource):
    def __init__(self):
        super().__init__(
            name="custom",
            board_url="{self.results["url"]}",
            company_name="Company Name",
            board_type="lever"
        )'''
        elif source_type == "Greenhouse":
            code = f'''class CustomSource(LeverGreenhouseSource):
    def __init__(self):
        super().__init__(
            name="custom",
            board_url="{self.results["url"]}",
            company_name="Company Name",
            board_type="greenhouse"
        )'''
        else:
            code = f"""# Custom HTML parser needed
# Found {self.results["jobs_found"]} jobs with selector: {selector}

class CustomSource(DiscoverySource):
    async def discover(self, keywords, location="remote", limit=50):
        # Parse HTML with selector: {selector}
        pass"""

        self.results["recommendation"] = {
            "type": source_type.lower() if source_type else "custom",
            "code": code,
        }

        console.print(
            Panel(code, title="[green]Suggested Implementation[/green]", border_style="green")
        )

    def _analyze_json_structure(self, data: Any) -> dict[str, Any]:
        """Analyze JSON structure to identify format."""
        if isinstance(data, dict):
            if "jobs" in data and isinstance(data["jobs"], list):
                # Check first job for Lever-specific fields
                if data["jobs"] and "lists" in data["jobs"][0]:
                    return {"type": "lever"}
                return {"type": "greenhouse"}
            return {"type": "dict"}
        elif isinstance(data, list):
            return {"type": "list"}
        return {"type": "unknown"}

    def _parse_lever_json(self, data: dict) -> list[dict]:
        """Parse Lever JSON format."""
        jobs = []
        for job in data.get("jobs", []):
            jobs.append(
                {
                    "title": job.get("text", ""),
                    "id": job.get("id", ""),
                    "department": job.get("categories", {}).get("department", ""),
                    "location": job.get("categories", {}).get("location", ""),
                }
            )
        return jobs

    def _parse_greenhouse_json(self, data: dict) -> list[dict]:
        """Parse Greenhouse JSON format."""
        jobs = []
        for job in data.get("jobs", []):
            jobs.append(
                {
                    "title": job.get("title", ""),
                    "id": job.get("id", ""),
                    "location": job.get("location", {}).get("name", ""),
                }
            )
        return jobs

    def _parse_generic_json_list(self, data: list, base_url: str) -> list[dict]:
        """Parse generic JSON list."""
        jobs = []
        for item in data[:10]:  # Limit to first 10
            if isinstance(item, dict):
                job = {
                    "title": item.get("title", item.get("name", "Unknown")),
                    "id": str(item.get("id", "")),
                }
                jobs.append(job)
        return jobs

    def _extract_sample_job_html(self, soup: BeautifulSoup, selector: str) -> dict | None:
        """Extract sample job from HTML."""
        try:
            element = soup.select_one(selector)
            if not element:
                return None

            # Try to find title
            title = (
                element.find("h2") or element.find("h3") or element.find("h4") or element.find("a")
            )

            # Try to find link
            link = element.find("a")
            url = link.get("href", "") if link else ""

            return {
                "title": title.get_text(strip=True) if title else "Unknown",
                "url": url,
                "raw_html": str(element)[:500],
            }
        except Exception:
            return None

    def _show_json_sample(self, data: dict, max_depth: int = 2) -> None:
        """Show sample of JSON structure."""
        sample = self._truncate_json(data)
        console.print("\n[dim]JSON Sample (truncated):[/dim]")
        console.print(Panel(json.dumps(sample, indent=2)[:1500], border_style="dim"))

    def _show_html_structure(self, soup: BeautifulSoup) -> None:
        """Show HTML structure hints."""
        console.print("\n[dim]HTML Structure Analysis:[/dim]")

        # Find all divs with class containing job/career
        job_divs = [
            d
            for d in soup.find_all("div", class_=True)
            if any(
                word in " ".join(d.get("class", [])).lower()
                for word in ["job", "career", "position", "opening"]
            )
        ]

        if job_divs:
            console.print(f"Found {len(job_divs)} divs with job/career classes")
            console.print("\n[dim]Sample classes found:[/dim]")
            classes = set()
            for div in job_divs[:10]:
                classes.update(div.get("class", []))
            for cls in sorted(classes)[:20]:
                console.print(f"  - {cls}")

    def _truncate_json(self, data: Any, max_items: int = 3) -> Any:
        """Truncate JSON for display."""
        if isinstance(data, dict):
            return {k: self._truncate_json(v, max_items) for k, v in list(data.items())[:max_items]}
        elif isinstance(data, list):
            return [self._truncate_json(item, max_items) for item in data[:max_items]]
        return data

    def _log_step(self, step: str, status: str, message: str) -> None:
        """Log a step result."""
        color = {
            "PASS": "green",
            "FAIL": "red",
            "WARN": "yellow",
            "INFO": "blue",
            "MANUAL": "magenta",
        }.get(status, "white")

        console.print(f"  [{color}]{status}[/{color}]: {message}")

        self.results["steps"].append(
            {
                "step": step,
                "status": status,
                "message": message,
            }
        )


async def test_feed_url(url: str, source_type: str = "auto") -> None:
    """CLI helper to test a feed URL."""
    tester = FeedTester()
    results = await tester.test_feed(url, source_type)

    console.print("\n" + "=" * 60)
    console.print("[bold]Summary[/bold]")
    console.print(f"URL: {results['url']}")
    console.print(
        f"Status: {'[green]✓ Success[/green]' if results['success'] else '[red]✗ Failed[/red]'}"
    )
    console.print(f"Jobs Found: {results.get('jobs_found', 0)}")

    if results.get("sample_job"):
        console.print("\n[dim]Sample Job:[/dim]")
        console.print(results["sample_job"])


if __name__ == "__main__":
    import asyncio
    import sys

    if len(sys.argv) < 2:
        print("Usage: python feed_tester.py <URL>")
        sys.exit(1)

    asyncio.run(test_feed_url(sys.argv[1]))
