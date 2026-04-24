"""Terminal output formatting for job leads."""

from datetime import datetime
from typing import Any

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from job_hound.core.models import JobLead, WorkLocation
from job_hound.processing.filters import CompensationAnalyzer


class TerminalExporter:
    """Export job leads to terminal with rich formatting."""

    def __init__(self):
        self.console = Console()
        self.analyzer = CompensationAnalyzer()

    def export(
        self,
        leads: list[JobLead],
        show_details: bool = True,
        sort_by: str = "discovered",
    ) -> None:
        """Display leads in terminal.

        Args:
            leads: List of job leads to display
            show_details: Whether to show full details
            sort_by: Sort field (discovered, salary, company)
        """
        if not leads:
            self.console.print(
                Panel(
                    "[yellow]No job leads found matching your criteria.[/yellow]",
                    title="Job Hound",
                    border_style="yellow",
                )
            )
            return

        # Sort leads
        if sort_by == "salary":
            leads = sorted(leads, key=lambda l: l.salary_max or l.salary_min or 0, reverse=True)
        elif sort_by == "company":
            leads = sorted(leads, key=lambda l: l.company.lower())
        else:
            leads = sorted(leads, key=lambda l: l.discovered_at, reverse=True)

        # Header
        self._print_header(len(leads))

        if show_details:
            for i, lead in enumerate(leads, 1):
                self._print_lead_detail(lead, i, len(leads))
        else:
            self._print_leads_table(leads)

        # Summary
        self._print_summary(leads)

    def _print_header(self, count: int) -> None:
        """Print report header."""
        header = Table.grid(padding=1)
        header.add_column(style="bold cyan")
        header.add_column()

        header.add_row("🐕 Job Hound", f"Found [bold green]{count}[/bold green] job leads")
        header.add_row("Generated:", datetime.now().strftime("%Y-%m-%d %H:%M"))

        self.console.print(Panel(header, border_style="cyan"))
        self.console.print()

    def _print_lead_detail(self, lead: JobLead, index: int, total: int) -> None:
        """Print detailed view of a single lead."""
        # Rating
        rating = self.analyzer.rate_opportunity(lead)
        score = rating["overall"]

        if score >= 8:
            score_color = "green"
        elif score >= 6:
            score_color = "yellow"
        else:
            score_color = "red"

        # Build content
        content = Table.grid(padding=(0, 2))
        content.add_column(style="dim")
        content.add_column()

        # Title with score badge
        title_text = Text()
        title_text.append(f"{lead.title}", style="bold white")
        title_text.append(f"  [Score: ", style="dim")
        title_text.append(f"{score:.1f}", style=f"bold {score_color}")
        title_text.append("]", style="dim")

        # Location badge
        if lead.work_location == WorkLocation.REMOTE:
            loc_badge = "[bold green]🌐 REMOTE[/bold green]"
        elif lead.work_location == WorkLocation.HYBRID:
            loc_badge = "[bold yellow]🏠 HYBRID[/bold yellow]"
        else:
            loc_badge = "[bold red]🏢 ONSITE[/bold red]"

        content.add_row("Title:", title_text)
        content.add_row("Company:", f"[cyan]{lead.company}[/cyan]")
        content.add_row("Location:", loc_badge)

        if lead.salary_range:
            content.add_row("Salary:", f"[green]{lead.salary_range}[/green]")

        if lead.experience_level:
            content.add_row("Level:", lead.experience_level.value)

        if lead.technologies:
            tech_str = ", ".join(lead.technologies[:10])
            content.add_row("Tech:", f"[dim]{tech_str}[/dim]")

        # Description (truncated)
        if lead.description:
            desc = lead.description[:300].replace("\n", " ")
            if len(lead.description) > 300:
                desc += "..."
            content.add_row("Description:", desc)

        # Links
        links = []
        if lead.application_url:
            links.append(f"[link={lead.application_url}]Apply[/link]")
        if lead.source_url:
            links.append(f"[link={lead.source_url}]Source[/link]")
        if links:
            content.add_row("Links:", " | ".join(links))

        # Source and date
        meta = f"[dim]Source: {lead.source.value}"
        if lead.posting_date:
            meta += f" | Posted: {lead.posting_date.strftime('%Y-%m-%d')}"
        meta += "[/dim]"
        content.add_row("", meta)

        panel = Panel(
            content, title=f"[dim]{index}/{total}[/dim]", border_style="blue", padding=(1, 2)
        )

        self.console.print(panel)
        self.console.print()

    def _print_leads_table(self, leads: list[JobLead]) -> None:
        """Print compact table view."""
        table = Table(
            title="Job Leads Summary", box=box.ROUNDED, show_header=True, header_style="bold cyan"
        )

        table.add_column("#", style="dim", width=4)
        table.add_column("Title", min_width=30)
        table.add_column("Company", min_width=20)
        table.add_column("Location", width=12)
        table.add_column("Salary", width=15)
        table.add_column("Source", width=12)

        for i, lead in enumerate(leads[:50], 1):
            location = (
                "🌐 Remote" if lead.work_location == WorkLocation.REMOTE else lead.location[:10]
            )
            salary = lead.salary_range or "—"

            table.add_row(
                str(i), lead.title[:45], lead.company[:25], location, salary, lead.source.value
            )

        self.console.print(table)

        if len(leads) > 50:
            self.console.print(f"[dim]... and {len(leads) - 50} more[/dim]")

    def _print_summary(self, leads: list[JobLead]) -> None:
        """Print summary statistics."""
        # Calculate stats
        sources: dict[str, int] = {}
        locations: dict[str, int] = {}
        salary_count = 0

        for lead in leads:
            sources[lead.source.value] = sources.get(lead.source.value, 0) + 1
            loc = lead.work_location.value
            locations[loc] = locations.get(loc, 0) + 1
            if lead.salary_range:
                salary_count += 1

        # Stats table
        stats = Table.grid(padding=2)
        stats.add_column(style="bold")
        stats.add_column()

        stats.add_row("Sources:", ", ".join(f"{k}: {v}" for k, v in sorted(sources.items())))
        stats.add_row("Locations:", ", ".join(f"{k}: {v}" for k, v in locations.items()))
        stats.add_row(
            "With salary:", f"{salary_count}/{len(leads)} ({100 * salary_count // len(leads)}%)"
        )

        self.console.print(Panel(stats, title="Summary", border_style="green"))

    def export_interactive(self, leads: list[JobLead]) -> list[JobLead]:
        """Interactive mode - allow user to mark interesting leads."""
        saved: list[JobLead] = []

        self.console.print("[bold]Interactive Review Mode[/bold]")
        self.console.print("Commands: [y]es/save, [n]ext/skip, [q]uit, [a]ll remaining\n")

        for i, lead in enumerate(leads, 1):
            self._print_lead_detail(lead, i, len(leads))

            while True:
                choice = (
                    self.console.input("[bold cyan]Action [y/n/q/a]:[/bold cyan] ").lower().strip()
                )

                if choice in ("y", "yes"):
                    saved.append(lead)
                    self.console.print("[green]✓ Saved[/green]\n")
                    break
                elif choice in ("n", "next", ""):
                    self.console.print("[dim]Skipped[/dim]\n")
                    break
                elif choice in ("q", "quit"):
                    return saved
                elif choice in ("a", "all"):
                    saved.extend(leads[i - 1 :])
                    return saved
                else:
                    self.console.print("[yellow]Invalid choice, try again[/yellow]")

        return saved
