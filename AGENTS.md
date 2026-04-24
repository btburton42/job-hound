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
│   ├── civic_tech.py   # Government/civic tech sources
│   ├── civic_tech_extended.py  # Extended civic tech boards
│   ├── nonprofit_vc.py # Nonprofit and VC-backed companies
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
│   ├── settings.py     # Pydantic settings with PII protection
│   └── feeds.py        # YAML feed configuration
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

## Discovery Sources

### Core Tech Sources
1. **Remotive** - Public API, always available
2. **Remote.co** - Scraping-based
3. **We Work Remotely** - RSS feed
4. **Hacker News** - "Who is Hiring?" threads
5. **LinkedIn** - Requires authentication (optional)

### Civic Tech / Government Sources (`--civic-tech`)
1. **USAJobs.gov** - Official federal jobs (API)
2. **US Digital Service (USDS)** - Federal tech modernization (Lever)
3. **Code for America** - Civic tech nonprofit (Lever)
4. **TechCongress** - Congressional tech fellows (Lever)

Extended civic tech sources in `data/feeds.yaml`:
- **BetaNYC** - NYC civic tech community
- **Cool Govtech** - Curated govtech jobs
- **Design Gigs for Good** - Design-focused
- **Digital Rights** - Digital rights jobs
- **Tekalo** - Tech for good
- **JusticeTech Download** - Justice tech newsletter
- **OpenGovJobs** - Government openings
- **Tech to Gov** - Career transition support
- **Recoding America** - Federal modernization
- And more...

### Nonprofit / VC Sources (`--nonprofit-vc`)
1. **Idealist** - Nonprofit jobs
2. **Y Combinator** - Startup jobs (Work at a Startup)
3. **SciTech VC Aggregator** - VC-backed science/tech companies:
   - Breakthrough Energy (climate)
   - Commonwealth Fusion (energy)
   - Helion Energy (fusion)
   - Relativity Space (aerospace)
   - Anduril (defense)
   - Palantir (data)
   - Scale AI (AI/ML)
   - OpenAI, Anthropic (AI safety)
4. **Impact Investing** - Social enterprise jobs

## Processing Pipeline
1. **Discovery** - Fetch from all sources
2. **Deduplication** - xxhash-based with URL matching
3. **Enrichment** - Salary extraction, normalization
4. **Filtering** - User-defined criteria + learned preferences
5. **Export** - Terminal or PDF

## Feed Testing & Profiling

### Test a Feed URL

```bash
# Test a job board
uv run job-hound test-feed https://jobs.lever.co/example

# Specify content type
uv run job-hound test-feed https://example.com/jobs --type json

# List known civic tech feeds
uv run job-hound test-feed --list-known
```

The tester will:
1. Validate the URL
2. Fetch content with proper headers
3. Detect content type (JSON, RSS, HTML)
4. Parse structure and extract job listings
5. Generate a code snippet for implementing the parser

### Profile and Save Feeds

Profile a new feed and automatically save it to `data/feeds.yaml`:

```bash
# Profile and save a feed
uv run job-hound profile https://jobs.company.com --name my-company --tag civic-tech

# Profile without saving (dry run)
uv run job-hound profile https://jobs.company.com --no-save

# Profile with auto-generated name
uv run job-hound profile https://jobs.company.com
```

### Bulk Import Feeds

Import multiple feeds from a YAML/JSON file:

```bash
# Import from YAML file
uv run job-hound import-feeds feeds_to_import.yaml

# Preview without saving (dry run)
uv run job-hound import-feeds feeds_to_import.yaml --dry-run

# Add tags to all imported feeds
uv run job-hound import-feeds feeds_to_import.yaml --tag civic-tech --tag nonprofit
```

Example `feeds_to_import.yaml`:
```yaml
- url: https://jobs.codeforamerica.org/
  name: code_for_america
  tags: [civic-tech, nonprofit]
  
- url: https://www.tekalo.org/
  name: tekalo
  tags: [civic-tech, tech-for-good]
  
- url: https://jobs.lever.co/usds
  name: usds
  tags: [government, civic-tech]
```

### Feed Management

```bash
# List all configured feeds
uv run job-hound feeds list

# Add a new feed manually
uv run job-hound feeds add --name my-feed --url https://jobs.example.com

# Enable/disable feeds
uv run job-hound feeds enable --name my-feed
uv run job-hound feeds disable --name my-feed

# Remove a feed
uv run job-hound feeds remove --name my-feed
```

### Feed Configuration File (`data/feeds.yaml`)

Feeds are stored in `data/feeds.yaml` with full configuration:

```yaml
- name: betanyc
  source_type: html
  url: https://talk.beta.nyc/c/jobs
  enabled: true
  keywords: [technology, engineer]
  tags: [civic-tech, nyc]
  leads_found: 0
  leads_reviewed: 0
  pass_count: 0
  pass_rate: 0.0
  parameters:
    selectors:
      container: tr
      title: td:nth-child(1)
      company: td:nth-child(2)
  notes: BetaNYC civic tech community jobs board
```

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

# Test and profile feeds
uv run job-hound test-feed https://jobs.example.com
uv run job-hound profile https://jobs.example.com --name example --tag civic-tech
uv run job-hound feeds list

# Review mode (Phase 2)
uv run job-hound review --limit 50
uv run job-hound review-stats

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

# Test and profile feeds
job-hound test-feed https://jobs.example.com
job-hound profile https://jobs.example.com --name example
```

## Testing

```bash
pytest tests/ -v
coverage run -m pytest
coverage report
```

## Phase 2: Feedback Loop & Learning

Added interactive review system with ML-based personalization:

### Review Commands

```bash
# Review pending leads interactively
uv run job-hound review --limit 50

# View review stats and learned patterns
uv run job-hound review-stats
```

### How It Works

1. **Review Mode**: Shows unreviewed leads one-by-one
   - Press `p` (pass), `f` (fail), or `s` (skip)
   - Select criteria tags (e.g., "Good Salary", "Interesting Tech")
   - Add optional notes

2. **Learning**: Automatically extracts patterns from your reviews
   - Technologies you like/dislike
   - Companies you prefer/avoid
   - Keywords in titles and descriptions
   - Salary preferences

3. **Discovery Filtering**: New discoveries automatically filtered by:
   - Learned preferences (deal breakers, liked tech)
   - Pattern scoring (ML-based match prediction)
   - Company ratings (pass/fail history)

### Data Storage (PII Protected)

| Table | Purpose |
|-------|---------|
| `job_reviews` | Your pass/fail decisions |
| `learned_patterns` | Extracted ML patterns |
| `company_ratings` | Company reputation scores |
| `user_preferences` | Aggregated preferences |
| `feeds.yaml` | Source configuration |

## Future Enhancements

- Add more sources (Indeed, GitHub Jobs API)
- Email alerts for new matches
- Application tracking
- Interview scheduling integration
- Salary trend analysis
- Web UI for review dashboard
