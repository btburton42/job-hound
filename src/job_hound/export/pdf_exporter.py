"""PDF export functionality for job leads."""

from datetime import datetime
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from job_hound.core.models import JobLead
from job_hound.config.settings import get_settings


class PDFExporter:
    """Export job leads to PDF format."""

    def __init__(self):
        self.settings = get_settings()
        self.styles = getSampleStyleSheet()

        # Custom styles
        self.styles.add(
            ParagraphStyle(
                name="JobTitle",
                parent=self.styles["Heading2"],
                fontSize=12,
                spaceAfter=6,
            )
        )
        self.styles.add(
            ParagraphStyle(
                name="Company",
                parent=self.styles["Normal"],
                fontSize=10,
                textColor=colors.HexColor("#1a5490"),
            )
        )
        self.styles.add(
            ParagraphStyle(
                name="Meta",
                parent=self.styles["Normal"],
                fontSize=9,
                textColor=colors.grey,
            )
        )
        self.styles.add(
            ParagraphStyle(
                name="Description",
                parent=self.styles["Normal"],
                fontSize=9,
                leading=12,
            )
        )

    def export(
        self,
        leads: list[JobLead],
        output_path: Path | None = None,
        title: str = "Job Leads Report",
    ) -> Path:
        """Export leads to PDF.

        Args:
            leads: List of job leads to export
            output_path: Path for output file (default: exports/job_leads_TIMESTAMP.pdf)
            title: Report title

        Returns:
            Path to generated PDF
        """
        if output_path is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = self.settings.exports_dir / f"job_leads_{timestamp}.pdf"

        # Ensure exports directory exists
        output_path.parent.mkdir(parents=True, exist_ok=True)

        doc = SimpleDocTemplate(
            str(output_path),
            pagesize=letter,
            rightMargin=0.75 * inch,
            leftMargin=0.75 * inch,
            topMargin=1 * inch,
            bottomMargin=1 * inch,
        )

        story: list[Any] = []

        # Title
        story.append(Paragraph(title, self.styles["Title"]))
        story.append(
            Paragraph(
                f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}", self.styles["Meta"]
            )
        )
        story.append(Paragraph(f"Total leads: {len(leads)}", self.styles["Meta"]))
        story.append(Spacer(1, 0.25 * inch))

        # Leads
        for lead in leads:
            story.extend(self._lead_to_elements(lead))
            story.append(Spacer(1, 0.15 * inch))

        doc.build(story)
        return output_path

    def _lead_to_elements(self, lead: JobLead) -> list[Any]:
        """Convert a JobLead to ReportLab elements."""
        elements: list[Any] = []

        # Title and company
        elements.append(
            Paragraph(f"<b>{self._escape_html(lead.title)}</b>", self.styles["JobTitle"])
        )
        elements.append(Paragraph(f"📍 {self._escape_html(lead.company)}", self.styles["Company"]))

        # Meta info
        meta_parts = []
        if lead.work_location.value != "remote":
            meta_parts.append(lead.work_location.value)
        if lead.salary_range:
            meta_parts.append(f"💰 {lead.salary_range}")
        if lead.experience_level:
            meta_parts.append(lead.experience_level.value)

        if meta_parts:
            elements.append(Paragraph(" | ".join(meta_parts), self.styles["Meta"]))

        # Technologies
        if lead.technologies:
            tech_str = ", ".join(lead.technologies[:8])
            elements.append(Paragraph(f"🔧 {self._escape_html(tech_str)}", self.styles["Meta"]))

        # Description (truncated)
        if lead.description:
            desc = lead.description[:500]
            if len(lead.description) > 500:
                desc += "..."
            elements.append(Paragraph(self._escape_html(desc), self.styles["Description"]))

        # Links
        links = []
        if lead.application_url:
            links.append(f'<a href="{lead.application_url}" color="blue">Apply</a>')
        if lead.source_url:
            links.append(f'<a href="{lead.source_url}" color="blue">Source</a>')

        if links:
            elements.append(Paragraph(" | ".join(links), self.styles["Normal"]))

        return elements

    def _escape_html(self, text: str) -> str:
        """Escape HTML special characters."""
        return (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
        )

    def export_summary_table(
        self,
        leads: list[JobLead],
        output_path: Path | None = None,
    ) -> Path:
        """Export a compact summary table to PDF."""
        if output_path is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = self.settings.exports_dir / f"job_summary_{timestamp}.pdf"

        doc = SimpleDocTemplate(
            str(output_path),
            pagesize=letter,
            rightMargin=0.5 * inch,
            leftMargin=0.5 * inch,
        )

        story: list[Any] = []
        story.append(Paragraph("Job Leads Summary", self.styles["Title"]))
        story.append(Spacer(1, 0.2 * inch))

        # Table data
        headers = ["Title", "Company", "Location", "Salary", "Source"]
        data = [headers]

        for lead in leads[:100]:  # Limit to 100 for table
            row = [
                lead.title[:50],
                lead.company[:30],
                lead.location[:20] or "Remote",
                lead.salary_range or "N/A",
                lead.source.value,
            ]
            data.append(row)

        table = Table(data, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a5490")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 10),
                    ("BOTTOMPADDING", (0, 0), (-1, 0), 12),
                    ("BACKGROUND", (0, 1), (-1, -1), colors.white),
                    ("GRID", (0, 0), (-1, -1), 1, colors.grey),
                    ("FONTSIZE", (0, 1), (-1, -1), 9),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#f5f5f5")],
                    ),
                ]
            )
        )

        story.append(table)
        doc.build(story)

        return output_path
