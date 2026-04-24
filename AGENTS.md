# Job Hound - Agent Session Documentation

## Session ID: 2026-04-23-job-pipeline-init

## Project Overview

Job Hound is a Python-based modular pipeline for discovering, processing, and exporting high-quality remote job leads for a government software engineer seeking remote, high-paying, dependable work.

### Architecture

```
job_hound/
├── core/               # Pipeline framework and data models
│   ├── models.py       # Pydantic models (JobLead, FilterCriteria, etc.)
│   └── pipeline.py     # Pipeline orchestration and stages
├── discovery/          # Job source discovery modules
│   ├── base.py         # Abstract base classes
│   ├── aggregators.py  # Remote.co, Remotive, We Work Remotely
│   ├── linkedin.py     # LinkedIn (requires auth)
│   └── hn_jobs.py      # Hacker News hiring threads
├── processing/         # Data processing modules
│   ├── deduplication.py # Deduplication engine
│   └── filters.py       # Filtering and compensation analysis
├── export/             # Output modules
│   ├── pdf_exporter.py  # PDF generation
│   └── terminal.py      # Rich terminal output
├── storage/            # Data persistence
│   ├── database.py      # SQLAlchemy with SQLite/Postgres
│   └── cache.py         # Redis/memory caching
├── config/             # Configuration
│   └── settings.py     # Pydantic settings with PII protection
└── cli.py              # Typer CLI interface
```

## Tech Stack

- **Python 3.11+** with type hints
- **uv** for package management
- **Pydantic v2** for data validation
- **SQLAlchemy 2.0** for ORM
- **Redis** for caching/dedup (optional)
- **ReportLab** for PDF generation
- **Rich/Typer** for CLI
- **aiohttp** for async HTTP
- **BeautifulSoup4** for HTML parsing

## Key Design Decisions

### PII Protection
- All database files (`data/`, `exports/`) are gitignored
- Secrets stored in `.env` file (never committed)
- Raw job data stored as hashes, not full content
- Configuration supports Postgres for production (data in DB volumes)

### Modularity
- Each discovery source is independent
- Pipeline stages are composable
- Easy to add new sources/filters/exporters
- Batch processing with concurrency control

### Discovery Sources
1. **Remotive** - Public API, always available
2. **Remote.co** - Scraping-based
3. **We Work Remotely** - RSS feed
4. **Hacker News** - "Who is Hiring?" threads
5. **LinkedIn** - Requires authentication (optional)

### Processing Pipeline
1. **Discovery** - Fetch from all sources
2. **Deduplication** - xxhash-based with URL matching
3. **Enrichment** - Salary extraction, normalization
4. **Filtering** - User-defined criteria
5. **Export** - Terminal or PDF

## Commands

### Using UV (Recommended - No pip install needed)

```bash
# Setup
uv sync                    # Install dependencies
uv sync --extra dev        # Include dev dependencies (pytest, mypy, ruff)

# Run via uv
uv run job-hound discover python senior remote --limit 50 --pdf
uv run job-hound discover "software engineer" --interactive
uv run job-hound filter --min-salary 150000 --tech python --tech aws
uv run job-hound stats
uv run job-hound export my_jobs.pdf --since-days 14

# Development
uv run pytest tests/ -v
uv run mypy src/job_hound
uv run ruff check src/
```

### Using pip (Traditional)

```bash
# Setup
pip install -e .

# Discovery
job-hound discover python senior remote --limit 50 --pdf
job-hound discover "software engineer" --interactive

# Filter existing leads
job-hound filter --min-salary 150000 --tech python --tech aws

# View stats
job-hound stats

# Export
job-hound export my_jobs.pdf --since-days 14
```

## Testing

```bash
pytest tests/ -v
coverage run -m pytest
coverage report
```

## Future Enhancements

- Add more sources (Indeed, GitHub Jobs API)
- Email alerts for new matches
- Application tracking
- Interview scheduling integration
- Salary trend analysis
