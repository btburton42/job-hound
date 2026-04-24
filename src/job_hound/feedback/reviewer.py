"""Interactive review interface for job leads."""

from typing import Any
from uuid import UUID

import structlog
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table

from job_hound.core.models import JobLead
from job_hound.feedback.learning import FeatureExtractor
from job_hound.feedback.models import JobReview, ReviewCriteria, ReviewVerdict
from job_hound.storage.database import DatabaseManager

console = Console()
logger = structlog.get_logger()


class InteractiveReviewer:
    """Interactive review interface for job leads."""

    VERDICT_OPTIONS = {
        "p": ReviewVerdict.PASS,
        "pass": ReviewVerdict.PASS,
        "y": ReviewVerdict.PASS,
        "yes": ReviewVerdict.PASS,
        "f": ReviewVerdict.FAIL,
        "fail": ReviewVerdict.FAIL,
        "n": ReviewVerdict.FAIL,
        "no": ReviewVerdict.FAIL,
        "s": ReviewVerdict.SKIP,
        "skip": ReviewVerdict.SKIP,
        "?": ReviewVerdict.SKIP,
    }

    CRITERIA_OPTIONS: dict[str, ReviewCriteria] = {
        # Positive criteria
        "1": ReviewCriteria.GOOD_SALARY,
        "2": ReviewCriteria.INTERESTING_TECH,
        "3": ReviewCriteria.GOOD_COMPANY,
        "4": ReviewCriteria.REMOTE_FRIENDLY,
        "5": ReviewCriteria.CLEARANCE_MATCH,
        "6": ReviewCriteria.GOVERNMENT_RELATED,
        "7": ReviewCriteria.CAREER_GROWTH,
        "8": ReviewCriteria.WORK_LIFE_BALANCE,
        # Negative criteria
        "a": ReviewCriteria.LOW_SALARY,
        "b": ReviewCriteria.BAD_TECH_STACK,
        "c": ReviewCriteria.UNKNOWN_COMPANY,
        "d": ReviewCriteria.NOT_REMOTE,
        "e": ReviewCriteria.TOO_JUNIOR,
        "f": ReviewCriteria.TOO_SENIOR,
        "g": ReviewCriteria.REQUIRE_ON_CALL,
        "h": ReviewCriteria.HIGH_TRAVEL,
        "i": ReviewCriteria.BORING_DOMAIN,
        "j": ReviewCriteria.STARTUP_RISKY,
        # Neutral
        "z": ReviewCriteria.UNCLEAR_DESCRIPTION,
        "x": ReviewCriteria.NO_SALARY_INFO,
    }

    def __init__(self, db: DatabaseManager | None = None):
        self.db = db or DatabaseManager()
        self.extractor = FeatureExtractor()
        self.reviews: list[JobReview] = []

    def review_leads(
        self,
        leads: list[JobLead],
        show_scores: bool = False,
    ) -> list[JobReview]:
        """Review a list of job leads interactively."""
        self.reviews = []

        console.print(
            Panel(
                "[bold cyan]Interactive Job Review Mode[/bold cyan]\n\n"
                "Commands:\n"
                "  [green]p/y[/green] = Pass (interested)\n"
                "  [red]f/n[/red] = Fail (not interested)\n"
                "  [yellow]s/?[/yellow] = Skip (uncertain)\n"
                "  [bold]q[/bold] = Quit and save\n\n"
                "After verdict, you'll select criteria tags.\n"
                "Type [bold]h[/bold] anytime for help.",
                title="🐕 Job Hound Review",
                border_style="cyan",
            )
        )
        console.print()

        for i, lead in enumerate(leads, 1):
            # Check if already reviewed
            existing = self.db.get_review_for_job(lead.id)
            if existing:
                console.print(f"[dim]{i}/{len(leads)}: Already reviewed - {lead.title}[/dim]")
                continue

            review = self._review_single(lead, i, len(leads), show_scores)
            if review:
                self.reviews.append(review)

                # Save immediately
                self.db.save_review(review)
                self.db.update_company_rating(lead.company, review.verdict)

            # Check for quit
            if hasattr(self, "_should_quit") and self._should_quit:
                break

        # Learn from reviews
        if self.reviews:
            self._update_learning()

        return self.reviews

    def _review_single(
        self,
        lead: JobLead,
        index: int,
        total: int,
        show_scores: bool,
    ) -> JobReview | None:
        """Review a single job lead."""
        # Display job
        self._display_job(lead, index, total)

        # Get verdict
        while True:
            choice = console.input("[bold cyan]Verdict [p/f/s/h/q]: [/bold cyan]").lower().strip()

            if choice == "q":
                self._should_quit = True
                return None

            if choice == "h":
                self._show_help()
                continue

            if choice in self.VERDICT_OPTIONS:
                verdict = self.VERDICT_OPTIONS[choice]
                break

            console.print("[yellow]Invalid choice. Type h for help.[/yellow]")

        if verdict == ReviewVerdict.SKIP:
            # Allow adding a note about why skipped
            console.print("\n[dim]Why are you skipping this lead?[/dim]")
            console.print("  [1] Not enough information in description")
            console.print("  [2] Need to research company first")  
            console.print("  [3] Interested but not ready to apply")
            console.print("  [4] Other (type your own note)")
            console.print("  [Enter] Just skip without note")
            
            skip_reason = console.input("Choice [1-4]: ").strip()
            notes = ""
            
            if skip_reason == "1":
                notes = "Skip: Insufficient job description - need more details"
            elif skip_reason == "2":
                notes = "Skip: Need to research company before deciding"
            elif skip_reason == "3":
                notes = "Skip: Interested but not ready to apply yet"
            elif skip_reason == "4":
                notes = console.input("Your note: ").strip()
                if notes:
                    notes = f"Skip: {notes}"
            
            # Create a skip review with note
            features = self.extractor.extract_all_features(lead)
            review = JobReview(
                job_id=lead.id,
                verdict=verdict,
                criteria=[],
                notes=notes,
                extracted_features=features,
            )
            console.print(f"[yellow]↷ Skipped with note[/yellow]\n")
            return review

        # Get criteria
        criteria = self._select_criteria(verdict)

        # Get notes
        notes = console.input("[dim]Notes (optional): [/dim]").strip()

        # Extract features
        features = self.extractor.extract_all_features(lead)

        # Create review
        review = JobReview(
            job_id=lead.id,
            verdict=verdict,
            criteria=criteria,
            notes=notes,
            extracted_features=features,
        )

        console.print(f"[green]✓ Review saved: {verdict.value.upper()}[/green]\n")
        return review

    def _display_job(self, lead: JobLead, index: int, total: int) -> None:
        """Display a job lead."""
        # Build content
        content_lines = [
            f"[bold white]{lead.title}[/bold white]",
            f"[cyan]{lead.company}[/cyan]",
            "",
        ]

        if lead.salary_range:
            content_lines.append(f"💰 {lead.salary_range}")

        if lead.technologies:
            tech_str = ", ".join(lead.technologies[:8])
            content_lines.append(f"🔧 {tech_str}")

        if lead.description:
            desc = lead.description[:400].replace("\n", " ")
            if len(lead.description) > 400:
                desc += "..."
            content_lines.append(f"\n{desc}")

        if lead.source_url:
            content_lines.append(f"\n[link={lead.source_url}]View Source[/link]")

        panel = Panel(
            "\n".join(content_lines),
            title=f"[dim]{index}/{total}[/dim]",
            border_style="blue",
            padding=(1, 2),
        )

        console.print(panel)

    def _select_criteria(self, verdict: ReviewVerdict) -> list[ReviewCriteria]:
        """Select criteria tags for a review."""
        criteria: list[ReviewCriteria] = []

        if verdict == ReviewVerdict.PASS:
            console.print("\n[dim]Select positive criteria (comma-separated):[/dim]")
            self._show_positive_criteria()
        else:
            console.print("\n[dim]Select negative criteria (comma-separated):[/dim]")
            self._show_negative_criteria()

        console.print("[dim]Press Enter to skip criteria selection[/dim]")

        choice = console.input("Criteria: ").strip()
        if not choice:
            return criteria

        for item in choice.split(","):
            item = item.strip().lower()
            if item in self.CRITERIA_OPTIONS:
                criteria.append(self.CRITERIA_OPTIONS[item])

        return criteria

    def _show_positive_criteria(self) -> None:
        """Show positive criteria options."""
        table = Table(show_header=False, box=None)
        table.add_column("Code", style="green", width=4)
        table.add_column("Criteria")

        table.add_row("1", "Good Salary")
        table.add_row("2", "Interesting Tech")
        table.add_row("3", "Good Company")
        table.add_row("4", "Remote Friendly")
        table.add_row("5", "Clearance Match")
        table.add_row("6", "Government Related")
        table.add_row("7", "Career Growth")
        table.add_row("8", "Work-Life Balance")

        console.print(table)

    def _show_negative_criteria(self) -> None:
        """Show negative criteria options."""
        table = Table(show_header=False, box=None)
        table.add_column("Code", style="red", width=4)
        table.add_column("Criteria")

        table.add_row("a", "Low Salary")
        table.add_row("b", "Bad Tech Stack")
        table.add_row("c", "Unknown Company")
        table.add_row("d", "Not Remote")
        table.add_row("e", "Too Junior")
        table.add_row("f", "Too Senior")
        table.add_row("g", "Requires On-Call")
        table.add_row("h", "High Travel")
        table.add_row("i", "Boring Domain")
        table.add_row("j", "Startup Risky")
        table.add_row("z", "Unclear Description")
        table.add_row("x", "No Salary Info")

        console.print(table)

    def _show_help(self) -> None:
        """Show help message."""
        help_text = """
[bold]Job Review Help[/bold]

Verdicts:
  p, pass, y, yes  = Interested / Good lead
  f, fail, n, no   = Not interested / Bad lead
  s, skip, ?       = Uncertain / Skip for now
  q                = Quit and save progress

Examples:
  p + 1,2,3        = Pass with Good Salary, Interesting Tech, Good Company
  f + a,b          = Fail due to Low Salary, Bad Tech Stack
"""
        console.print(Panel(help_text, title="Help", border_style="yellow"))

    def _update_learning(self) -> None:
        """Update learned patterns from reviews."""
        from job_hound.feedback.learning import PatternLearner

        learner = PatternLearner()

        # Learn patterns
        patterns = learner.learn_from_reviews(self.reviews)

        # Save patterns
        for pattern in patterns:
            self.db.save_pattern(pattern)

        # Update user preferences
        preferences = self.db.get_user_preferences()
        preferences = learner.update_preferences(preferences, self.reviews)
        self.db.update_user_preferences(preferences)

        console.print(f"[green]✓ Learned {len(patterns)} new patterns from your reviews[/green]")

    def review_pending_leads(
        self,
        limit: int = 50,
        since_days: int = 7,
    ) -> list[JobReview]:
        """Review leads that haven't been reviewed yet."""
        from datetime import datetime, timedelta

        # Get unreviewed leads
        since = datetime.utcnow() - timedelta(days=since_days)
        leads = self.db.get_leads(since=since, limit=limit)

        # Filter out already reviewed
        unreviewed: list[JobLead] = []
        for lead in leads:
            if not self.db.get_review_for_job(lead.id):
                unreviewed.append(lead)

        if not unreviewed:
            console.print("[yellow]No unreviewed leads found![/yellow]")
            return []

        console.print(f"[cyan]Found {len(unreviewed)} unreviewed leads[/cyan]\n")
        return self.review_leads(unreviewed)

    def show_review_stats(self) -> None:
        """Display review statistics."""
        stats = self.db.get_review_stats()

        table = Table(title="Review Statistics", box=None)
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="white")

        table.add_row("Total Reviews", str(stats["total_reviews"]))
        table.add_row("Passes", f"[green]{stats['pass_count']}[/green]")
        table.add_row("Fails", f"[red]{stats['fail_count']}[/red]")
        table.add_row("Skipped", str(stats["skip_count"]))
        table.add_row("Learned Patterns", str(stats["learned_patterns"]))
        table.add_row("Rated Companies", str(stats["rated_companies"]))

        if stats["total_reviews"] > 0:
            pass_rate = (stats["pass_count"] / stats["total_reviews"]) * 100
            table.add_row("Pass Rate", f"{pass_rate:.1f}%")

        console.print(table)
