"""Command-line interface for Job Hound."""

import asyncio
from pathlib import Path
from typing import Optional

import structlog
import typer
from rich.console import Console

from job_hound.core.models import FilterCriteria, PipelineContext
from job_hound.core.pipeline import Pipeline
from job_hound.config.settings import get_settings
from job_hound.discovery.aggregators import (
    RemoteCoSource,
    RemotiveSource,
    WeWorkRemotelySource,
)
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


def create_discovery_manager() -> DiscoveryManager:
    """Create and configure discovery manager."""
    manager = DiscoveryManager()

    # Register sources
    manager.register(RemotiveSource())
    manager.register(RemoteCoSource())
    manager.register(WeWorkRemotelySource())
    manager.register(HackerNewsJobsSource())
    manager.register(LinkedInSource())

    return manager


async def run_discovery(
    keywords: list[str],
    limit_per_source: int = 50,
) -> PipelineContext:
    """Run the full discovery pipeline."""
    settings = get_settings()
    manager = create_discovery_manager()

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

    # Save to database
    console.print("[cyan]💾 Saving to database...[/cyan]")
    db = DatabaseManager()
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
) -> None:
    """Run job discovery pipeline."""
    context = asyncio.run(run_discovery(keywords, limit))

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


def main() -> None:
    """Entry point."""
    app()


if __name__ == "__main__":
    main()
