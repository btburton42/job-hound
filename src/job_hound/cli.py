"""Command-line interface for Job Hound."""

import asyncio
from pathlib import Path
from typing import Optional

import structlog
import typer
from rich.console import Console
from rich.table import Table

from job_hound.core.models import FilterCriteria, PipelineContext
from job_hound.core.pipeline import Pipeline
from job_hound.config.settings import get_settings
from job_hound.discovery.aggregators import (
    RemoteCoSource,
    RemotiveSource,
    WeWorkRemotelySource,
)
from job_hound.discovery.civic_tech import CivicTechAggregatorSource
from job_hound.discovery.nonprofit_vc import NonprofitVCAggregator
from job_hound.discovery.hn_jobs import HackerNewsJobsSource
from job_hound.discovery.base import DiscoveryManager
from job_hound.discovery.linkedin import LinkedInSource
from job_hound.export.pdf_exporter import PDFExporter
from job_hound.export.terminal import TerminalExporter
from job_hound.processing.deduplication import DeduplicationEngine
from job_hound.processing.filters import CompensationAnalyzer, FilterEngine, SmartFilters
from job_hound.storage.database import DatabaseManager

# Configure logging
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.dev.ConsoleRenderer(),
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)

app = typer.Typer(
    name="job-hound",
    help="Discover and process high-quality remote job leads",
    no_args_is_help=True,
)
console = Console()


def create_discovery_manager(
    include_civic_tech: bool = False,
    include_nonprofit_vc: bool = False,
) -> DiscoveryManager:
    """Create and configure discovery manager."""
    manager = DiscoveryManager()

    # Register core sources
    manager.register(RemotiveSource())
    manager.register(RemoteCoSource())
    manager.register(WeWorkRemotelySource())
    manager.register(HackerNewsJobsSource())
    manager.register(LinkedInSource())

    # Register civic tech sources
    if include_civic_tech:
        manager.register(CivicTechAggregatorSource())

    # Register nonprofit/VC sources
    if include_nonprofit_vc:
        manager.register(NonprofitVCAggregator())

    return manager


async def run_discovery(
    keywords: list[str],
    limit_per_source: int = 50,
    include_civic_tech: bool = False,
    include_nonprofit_vc: bool = False,
) -> PipelineContext:
    """Run the full discovery pipeline."""
    settings = get_settings()
    manager = create_discovery_manager(
        include_civic_tech=include_civic_tech,
        include_nonprofit_vc=include_nonprofit_vc,
    )

    # Create context
    context = PipelineContext(
        config={
            "keywords": keywords,
            "limit_per_source": limit_per_source,
        }
    )

    # Discovery stage
    console.print(f"[cyan]🔍 Discovering jobs for: {', '.join(keywords)}...[/cyan]")
    leads = await manager.discover_all(
        keywords=keywords,
        location="remote",
        limit_per_source=limit_per_source,
    )
    context.leads = leads
    console.print(f"[green]✓ Found {len(leads)} leads[/green]")

    # Deduplication stage
    console.print("[cyan]🔄 Deduplicating leads...[/cyan]")
    engine = DeduplicationEngine()
    unique_leads, dup_count = engine.deduplicate(leads)
    context.leads = unique_leads
    context.deduplicated_count = dup_count
    console.print(
        f"[green]✓ {len(unique_leads)} unique leads ({dup_count} duplicates removed)[/green]"
    )

    # Enrichment stage
    console.print("[cyan]💰 Analyzing compensation...[/cyan]")
    analyzer = CompensationAnalyzer()
    context.leads = [analyzer.normalize_salary(lead) for lead in context.leads]
    console.print(f"[green]✓ Analyzed {len(context.leads)} leads[/green]")

    # Learned preferences filtering
    console.print("[cyan]🤖 Applying learned preferences...[/cyan]")
    db = DatabaseManager()
    prefs = db.get_user_preferences()
    patterns = db.get_patterns(min_confidence=0.5)

    if patterns:
        from job_hound.feedback.learning import PatternMatcher

        matcher = PatternMatcher(patterns)
        scored_leads = []

        for lead in context.leads:
            score_result = matcher.score_lead(lead)

            # Add score to lead metadata
            lead.raw_data["ml_score"] = score_result["score"]
            lead.raw_data["ml_recommendation"] = score_result["recommendation"]

            # Filter out poor matches if we have enough patterns
            if score_result["recommendation"] != "avoid":
                scored_leads.append(lead)

        # Also apply user preferences
        filtered_leads = []
        for lead in scored_leads:
            keep = True

            # Check deal breakers
            for breaker in prefs.deal_breakers:
                if breaker in str(lead.description).lower():
                    keep = False
                    break

            # Check preferred salary
            if prefs.preferred_salary_min and lead.salary_max:
                if lead.salary_max < prefs.preferred_salary_min:
                    keep = False

            if keep:
                filtered_leads.append(lead)

        filtered_count = len(context.leads) - len(filtered_leads)
        context.leads = filtered_leads
        console.print(
            f"[green]✓ Filtered by preferences: {len(filtered_leads)} leads ({filtered_count} removed)[/green]"
        )
    else:
        console.print(
            "[dim]No learned preferences yet. Use 'review' command to train the system.[/dim]"
        )

    # Save to database
    console.print("[cyan]💾 Saving to database...[/cyan]")
    saved_count = db.save_leads(context.leads)
    console.print(f"[green]✓ Saved {saved_count} new leads[/green]")

    return context


@app.command()
def discover(
    keywords: list[str] = typer.Argument(..., help="Job keywords to search for"),
    limit: int = typer.Option(50, "--limit", "-l", help="Max leads per source"),
    export_pdf: bool = typer.Option(False, "--pdf", help="Export to PDF"),
    min_salary: Optional[int] = typer.Option(None, "--min-salary", help="Minimum salary filter"),
    remote_only: bool = typer.Option(True, "--remote/--no-remote", help="Remote only filter"),
    interactive: bool = typer.Option(False, "--interactive", "-i", help="Interactive review mode"),
    civic_tech: bool = typer.Option(
        False,
        "--civic-tech",
        help="Include civic tech/government sources (USDS, Code for America, etc.)",
    ),
    nonprofit_vc: bool = typer.Option(
        False,
        "--nonprofit-vc",
        help="Include nonprofit and VC/sci-tech sources (Idealist, YC, etc.)",
    ),
    test_feed: Optional[str] = typer.Option(
        None, "--test-feed", help="Test a custom job board URL"
    ),
) -> None:
    """Run job discovery pipeline."""
    # Test feed mode
    if test_feed:
        from job_hound.discovery.feed_tester import FeedTester

        tester = FeedTester()
        result = asyncio.run(tester.test_feed(test_feed))
        return

    context = asyncio.run(
        run_discovery(
            keywords,
            limit,
            include_civic_tech=civic_tech,
            include_nonprofit_vc=nonprofit_vc,
        )
    )

    # Apply filters
    criteria = FilterCriteria(
        remote_only=remote_only,
        min_salary=min_salary,
    )

    if min_salary or remote_only:
        console.print("[cyan]🔍 Applying filters...[/cyan]")
        engine = FilterEngine()
        context.filtered_leads, _ = engine.filter_leads(context.leads, criteria)
        console.print(f"[green]✓ {len(context.filtered_leads)} leads match criteria[/green]")
    else:
        context.filtered_leads = context.leads

    # Export
    if interactive:
        exporter = TerminalExporter()
        saved = exporter.export_interactive(context.filtered_leads)
        console.print(f"\n[bold green]Saved {len(saved)} leads[/bold green]")
    else:
        exporter = TerminalExporter()
        exporter.export(context.filtered_leads, show_details=True)

    if export_pdf:
        pdf_exporter = PDFExporter()
        output_path = pdf_exporter.export(
            context.filtered_leads, title=f"Job Leads: {', '.join(keywords)}"
        )
        console.print(f"\n[green]📄 PDF exported to: {output_path}[/green]")


@app.command()
def filter_leads(
    min_salary: Optional[int] = typer.Option(None, "--min-salary"),
    max_salary: Optional[int] = typer.Option(None, "--max-salary"),
    tech: Optional[list[str]] = typer.Option(None, "--tech"),
    exclude_tech: Optional[list[str]] = typer.Option(None, "--exclude-tech"),
    remote_only: bool = typer.Option(True, "--remote/--no-remote"),
    recent_days: int = typer.Option(30, "--recent-days"),
    export_pdf: bool = typer.Option(False, "--pdf"),
) -> None:
    """Filter existing leads from database."""
    db = DatabaseManager()

    # Get recent leads
    from datetime import datetime, timedelta

    since = datetime.utcnow() - timedelta(days=recent_days)
    leads = db.get_leads(since=since, limit=1000)

    console.print(f"[cyan]📊 Loaded {len(leads)} leads from database[/cyan]")

    # Build criteria
    criteria = FilterCriteria(
        min_salary=min_salary,
        max_salary=max_salary,
        required_technologies=tech or [],
        excluded_technologies=exclude_tech or [],
        remote_only=remote_only,
    )

    # Apply filters
    engine = FilterEngine()
    matching, rejected = engine.filter_leads(leads, criteria)

    # Export
    exporter = TerminalExporter()
    exporter.export(matching, show_details=True)

    if export_pdf:
        pdf_exporter = PDFExporter()
        output_path = pdf_exporter.export(matching)
        console.print(f"\n[green]📄 PDF exported to: {output_path}[/green]")


@app.command()
def stats() -> None:
    """Show database statistics."""
    db = DatabaseManager()
    stats_data = db.get_stats()

    console.print("[bold cyan]📊 Job Hound Statistics[/bold cyan]")
    console.print(f"Total leads: [bold]{stats_data['total_leads']}[/bold]")
    console.print(f"Discovered today: [bold]{stats_data['discovered_today']}[/bold]")

    if stats_data["source_breakdown"]:
        console.print("\n[bold]By source:[/bold]")
        for source, count in sorted(stats_data["source_breakdown"].items()):
            console.print(f"  {source}: {count}")


@app.command()
def export(
    output: Path = typer.Argument(..., help="Output file path"),
    since_days: int = typer.Option(7, "--since-days"),
    format: str = typer.Option("pdf", "--format", help="Export format (pdf, json)"),
) -> None:
    """Export leads to file."""
    db = DatabaseManager()

    from datetime import datetime, timedelta

    since = datetime.utcnow() - timedelta(days=since_days)
    leads = db.get_leads(since=since)

    if format == "pdf":
        exporter = PDFExporter()
        output_path = exporter.export(leads, output_path=output)
    else:
        # JSON export
        import json

        output_path = output
        data = [lead.model_dump(mode="json") for lead in leads]
        with open(output_path, "w") as f:
            json.dump(data, f, indent=2, default=str)

    console.print(f"[green]✓ Exported {len(leads)} leads to {output_path}[/green]")


@app.command()
def config() -> None:
    """Show current configuration."""
    settings = get_settings()

    console.print("[bold cyan]⚙️  Configuration[/bold cyan]")
    console.print(f"App environment: {settings.app_env}")
    console.print(f"Database: {settings.effective_db_url}")
    console.print(f"Redis: {settings.redis_url or 'Not configured'}")
    console.print(f"Data directory: {settings.data_dir}")
    console.print(f"Exports directory: {settings.exports_dir}")
    linkedin_configured = (
        settings.linkedin_email is not None or settings.linkedin_api_key is not None
    )
    console.print(f"\nLinkedIn configured: {'✓' if linkedin_configured else '✗'}")


@app.command(name="review")
def review_jobs(
    limit: int = typer.Option(50, "--limit", "-l", help="Max leads to review"),
    since_days: int = typer.Option(7, "--since-days", help="Review leads from last N days"),
    show_scores: bool = typer.Option(False, "--scores", help="Show ML scores"),
) -> None:
    """Review pending job leads interactively."""
    from job_hound.feedback.reviewer import InteractiveReviewer

    reviewer = InteractiveReviewer()
    reviews = reviewer.review_pending_leads(limit=limit, since_days=since_days)

    if reviews:
        console.print(f"\n[bold green]✓ Completed {len(reviews)} reviews[/bold green]")
        reviewer.show_review_stats()
    else:
        console.print("[yellow]No jobs to review. Run 'discover' first.[/yellow]")


@app.command(name="review-stats")
def review_statistics() -> None:
    """Show review and learning statistics."""
    from job_hound.feedback.reviewer import InteractiveReviewer

    reviewer = InteractiveReviewer()
    reviewer.show_review_stats()

    # Show learned preferences
    db = DatabaseManager()
    prefs = db.get_user_preferences()

    if prefs.liked_technologies or prefs.disliked_technologies:
        console.print("\n[bold cyan]Learned Preferences:[/bold cyan]")
        if prefs.liked_technologies:
            console.print(f"  [green]Liked tech:[/green] {', '.join(prefs.liked_technologies)}")
        if prefs.disliked_technologies:
            console.print(f"  [red]Disliked tech:[/red] {', '.join(prefs.disliked_technologies)}")
        if prefs.liked_companies:
            console.print(f"  [green]Liked companies:[/green] {', '.join(prefs.liked_companies)}")
        if prefs.preferred_salary_min:
            console.print(f"  [green]Preferred salary:[/green] ${prefs.preferred_salary_min:,}+")

    # Show patterns
    patterns = db.get_patterns(min_confidence=0.5)
    if patterns:
        console.print(f"\n[bold cyan]Top Patterns ({len(patterns)} total):[/bold cyan]")
        positive = [p for p in patterns if p.pattern_type == "positive"][:5]
        negative = [p for p in patterns if p.pattern_type == "negative"][:5]

        if positive:
            console.print("  [green]Positive indicators:[/green]")
            for p in positive:
                console.print(
                    f"    • {p.feature_value} ({p.feature_type}, conf: {p.confidence:.2f})"
                )

        if negative:
            console.print("  [red]Negative indicators:[/red]")
            for p in negative:
                console.print(
                    f"    • {p.feature_value} ({p.feature_type}, conf: {p.confidence:.2f})"
                )


@app.command(name="test-feed")
def test_feed(
    url: str = typer.Argument(..., help="Job board URL to test"),
    source_type: str = typer.Option("auto", "--type", help="Source type (auto, json, rss, html)"),
    list_known: bool = typer.Option(False, "--list-known", help="List known civic tech feeds"),
) -> None:
    """Test and debug a job board feed URL."""
    from job_hound.discovery.feed_tester import FeedTester
    import asyncio

    if list_known:
        tester = FeedTester()
        console.print("\n[bold cyan]Known Civic Tech Job Feeds:[/bold cyan]\n")

        table = Table(show_header=True, header_style="bold")
        table.add_column("Name")
        table.add_column("URL")
        table.add_column("Type")
        table.add_column("Description")

        for name, config in tester.KNOWN_CIVIC_TECH_FEEDS.items():
            table.add_row(
                name.replace("_", " ").title(),
                config["url"],
                config["type"],
                config.get("description", "")[:50],
            )

        console.print(table)
        console.print("\n[dim]Test any feed with: job-hound test-feed <URL>[/dim]")
        return

    tester = FeedTester()
    results = asyncio.run(tester.test_feed(url, source_type))

    console.print("\n" + "=" * 60)
    if results["success"]:
        console.print("[bold green]✓ Feed test successful[/bold green]")
        console.print(f"Found {results['jobs_found']} jobs")
        if results.get("recommendation"):
            console.print("\n[bold]Recommended implementation:[/bold]")
            console.print(Panel(results["recommendation"]["code"], border_style="green"))
    else:
        console.print("[bold red]✗ Feed test failed[/bold red]")
        console.print("Review the steps above for errors")


@app.command(name="feeds")
def manage_feeds(
    action: str = typer.Argument("list", help="Action: list, add, remove, enable, disable"),
    name: Optional[str] = typer.Option(None, "--name", help="Feed name"),
    url: Optional[str] = typer.Option(None, "--url", help="Feed URL"),
) -> None:
    """Manage job feed sources (YAML-based)."""
    from job_hound.config.feeds import FeedManager

    manager = FeedManager()

    if action == "list":
        feeds = manager.list_feeds()
        if not feeds:
            console.print("[yellow]No feeds configured. Use 'feeds add' to add one.[/yellow]")
            return

        table = Table(title="Configured Feeds")
        table.add_column("Name", style="cyan")
        table.add_column("Type")
        table.add_column("Status")
        table.add_column("Pass Rate")
        table.add_column("Last Run")

        for feed in feeds:
            status = "✓" if feed.enabled else "✗"
            pass_rate = f"{feed.pass_rate:.0%}" if feed.leads_reviewed > 0 else "N/A"
            last_run = feed.last_run.strftime("%Y-%m-%d") if feed.last_run else "Never"
            table.add_row(feed.name, feed.source_type, status, pass_rate, last_run)

        console.print(table)

    elif action == "add":
        if not name or not url:
            console.print("[red]Error: --name and --url required for add[/red]")
            raise typer.Exit(1)
        manager.add_feed(name, url)
        console.print(f"[green]✓ Added feed: {name}[/green]")

    elif action == "remove":
        if not name:
            console.print("[red]Error: --name required for remove[/red]")
            raise typer.Exit(1)
        manager.remove_feed(name)
        console.print(f"[green]✓ Removed feed: {name}[/green]")

    elif action in ("enable", "disable"):
        if not name:
            console.print("[red]Error: --name required[/red]")
            raise typer.Exit(1)
        enabled = action == "enable"
        manager.update_feed(name, {"enabled": enabled})
        console.print(f"[green]✓ Feed {name} {'enabled' if enabled else 'disabled'}[/green]")


@app.command(name="profile")
def profile_feed(
    url: str = typer.Argument(..., help="Feed URL to profile"),
    name: Optional[str] = typer.Option(
        None, "--name", help="Feed name (auto-generated if not provided)"
    ),
    tags: Optional[list[str]] = typer.Option(None, "--tag", help="Tags to add to feed"),
    save: bool = typer.Option(True, "--save/--no-save", help="Save to feeds.yaml"),
) -> None:
    """Profile a feed, test it, and optionally save to configuration."""
    import asyncio
    from job_hound.discovery.feed_tester import FeedTester
    from job_hound.config.feeds import FeedManager

    tester = FeedTester()

    # Step 1: Test the feed
    console.print(f"[bold cyan]Profiling feed: {url}[/bold cyan]")
    results = asyncio.run(tester.test_feed(url, "auto"))

    # Step 2: Show results
    console.print("\n" + "=" * 60)
    if results["success"]:
        console.print("[bold green]✓ Feed profiling successful[/bold green]")
        console.print(f"Jobs found: {results['jobs_found']}")
        console.print(f"Content type: {results.get('content_type', 'unknown')}")
        console.print(f"Detected type: {results.get('recommended_type', 'unknown')}")

        # Generate feed name if not provided
        feed_name = name or results.get("detected_name") or _generate_feed_name(url)

        # Step 3: Create feed configuration
        feed_config = {
            "name": feed_name,
            "url": url,
            "source_type": results.get("recommended_type", "html"),
            "enabled": True,
            "keywords": [],
            "leads_found": results["jobs_found"],
            "notes": f"Auto-profiled on {datetime.now().isoformat()}",
            "tags": list(tags) if tags else [],
        }

        if results.get("recommended_selector"):
            feed_config["parameters"] = {
                "selectors": {"container": results["recommended_selector"]}
            }

        # Step 4: Show preview
        console.print("\n[bold]Generated Feed Configuration:[/bold]")
        console.print(Panel(yaml.dump([feed_config]), border_style="blue"))

        # Step 5: Save if requested
        if save:
            manager = FeedManager()
            try:
                manager.add_feed(
                    name=feed_config["name"],
                    url=feed_config["url"],
                    source_type=feed_config["source_type"],
                    keywords=feed_config["keywords"],
                )
                # Update with additional info
                manager.update_feed(
                    feed_config["name"],
                    {
                        "parameters": feed_config.get("parameters", {}),
                        "notes": feed_config["notes"],
                        "tags": feed_config["tags"],
                    },
                )
                console.print(
                    f"[bold green]✓ Saved to feeds.yaml as '{feed_config['name']}'[/bold green]"
                )
            except ValueError as e:
                console.print(f"[yellow]Note: {e}[/yellow]")
                if typer.confirm("Update existing feed?"):
                    manager.update_feed(feed_config["name"], feed_config)
                    console.print(f"[green]✓ Updated feed '{feed_config['name']}'[/green]")
    else:
        console.print("[bold red]✗ Feed profiling failed[/bold red]")
        console.print("The feed could not be automatically profiled.")
        console.print("You may need to manually inspect the source or add a custom parser.")


@app.command(name="import-feeds")
def import_feeds(
    file_path: Path = typer.Argument(..., help="YAML or JSON file with feed URLs"),
    tags: Optional[list[str]] = typer.Option(
        None, "--tag", help="Tags to add to all imported feeds"
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview without saving"),
) -> None:
    """Import multiple feeds from a YAML/JSON file."""
    import asyncio
    from job_hound.discovery.feed_tester import FeedTester
    from job_hound.config.feeds import FeedManager

    tester = FeedTester()
    manager = FeedManager()

    # Load file
    try:
        with open(file_path, "r") as f:
            if file_path.suffix in (".yaml", ".yml"):
                import yaml

                data = yaml.safe_load(f)
            else:
                import json

                data = json.load(f)
    except Exception as e:
        console.print(f"[red]Failed to load file: {e}[/red]")
        return

    # Expected format: list of URLs or list of feed objects
    feeds_to_import: list[dict] = []
    if isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                feeds_to_import.append({"url": item})
            elif isinstance(item, dict):
                feeds_to_import.append(item)
    elif isinstance(data, dict) and "feeds" in data:
        feeds_to_import = data["feeds"]

    console.print(f"[bold cyan]Importing {len(feeds_to_import)} feeds...[/bold cyan]\n")

    successful = 0
    failed = 0

    for feed_data in feeds_to_import:
        url = feed_data.get("url") or feed_data.get("link")
        if not url:
            console.print(f"[yellow]Skipping entry without URL: {feed_data}[/yellow]")
            continue

        name = feed_data.get("name") or feed_data.get("title") or _generate_feed_name(url)

        # Test feed
        console.print(f"Testing: {name} ({url})")
        results = asyncio.run(tester.test_feed(url, "auto"))

        if results["success"]:
            config = {
                "name": name,
                "url": url,
                "source_type": results.get("recommended_type", "html"),
                "enabled": True,
                "keywords": feed_data.get("keywords", []),
                "notes": feed_data.get("notes", f"Imported from {file_path}"),
                "tags": list(tags) if tags else feed_data.get("tags", []),
            }

            if results.get("recommended_selector"):
                config["parameters"] = {"selectors": {"container": results["recommended_selector"]}}

            if not dry_run:
                try:
                    existing = manager.get_feed(name)
                    if existing:
                        manager.update_feed(name, config)
                        console.print(f"  [green]✓ Updated: {name}[/green]")
                    else:
                        manager.add_feed(
                            name, url, config["source_type"], config.get("keywords", [])
                        )
                        manager.update_feed(
                            name, {k: v for k, v in config.items() if k not in ["name", "url"]}
                        )
                        console.print(f"  [green]✓ Added: {name}[/green]")
                    successful += 1
                except Exception as e:
                    console.print(f"  [red]✗ Error saving: {e}[/red]")
                    failed += 1
            else:
                console.print(f"  [dim]Would add: {name}[/dim]")
                successful += 1
        else:
            console.print(f"  [red]✗ Failed to profile: {name}[/red]")
            failed += 1

    console.print(f"\n[bold]Import complete:[/bold] {successful} successful, {failed} failed")
    if dry_run:
        console.print("[dim]Dry run - no changes saved. Run without --dry-run to save.[/dim]")


def _generate_feed_name(url: str) -> str:
    """Generate a feed name from URL."""
    from urllib.parse import urlparse

    parsed = urlparse(url)
    domain = parsed.netloc.replace("www.", "").replace(".", "_")
    path = parsed.path.strip("/").replace("/", "_")[:30]
    name = f"{domain}_{path}" if path else domain
    return name.lower().replace("__", "_").rstrip("_")


def main() -> None:
    """Entry point."""
    app()


if __name__ == "__main__":
    main()
