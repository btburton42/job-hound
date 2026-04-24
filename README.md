# 🐕 Job Hound

A modular Python pipeline for discovering high-quality remote job leads. Built for government software engineers seeking dependable, high-paying remote work.

## Features

- **Multi-Source Discovery**: Remotive, Remote.co, We Work Remotely, Hacker News, LinkedIn
- **Smart Deduplication**: xxhash-based with cross-source detection
- **Compensation Analysis**: Automatic salary extraction and normalization
- **Flexible Filtering**: By salary, tech stack, location, experience level
- **PII-Safe Storage**: SQLite/Postgres with gitignored data volumes
- **Rich Exports**: Terminal (interactive) or PDF output

## Quick Start

```bash
# Install dependencies
uv sync

# Copy environment template
cp .env.example .env

# Run discovery
job-hound discover python senior remote --pdf

# Interactive mode
job-hound discover "software engineer" -i
```

## Commands

| Command | Description |
|---------|-------------|
| `discover` | Run job discovery pipeline |
| `filter` | Filter existing database leads |
| `stats` | Show database statistics |
| `export` | Export leads to PDF/JSON |
| `config` | Show current configuration |

## Project Structure

```
job_hound/
├── core/          # Pipeline framework
├── discovery/     # Job source modules
├── processing/    # Deduplication & filtering
├── export/        # Output formats
├── storage/       # Database & cache
└── cli.py         # CLI interface
```

## Configuration

All sensitive configuration goes in `.env` (gitignored):

```env
# Database
DATABASE_URL=sqlite:///data/jobs.db

# Optional: LinkedIn
LINKEDIN_EMAIL=your@email.com
LINKEDIN_PASSWORD=your_password

# Optional: Redis for caching
REDIS_URL=redis://localhost:6379/0
```

## Development

```bash
# Run tests
pytest tests/ -v

# Type checking
mypy src/job_hound

# Linting
ruff check src/
```

## License

MIT
