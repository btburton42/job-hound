"""Database storage with PII protection."""

import json
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    String,
    create_engine,
)
from sqlalchemy.orm import declarative_base, sessionmaker

from job_hound.core.models import JobLead, LeadSource, WorkLocation, JobType, ExperienceLevel
from job_hound.config.settings import get_settings

logger = structlog.get_logger()

Base = declarative_base()


class JobLeadModel(Base):
    """SQLAlchemy model for job leads."""

    __tablename__ = "job_leads"

    id = Column(String(36), primary_key=True)
    title = Column(String(500), nullable=False, index=True)
    company = Column(String(200), nullable=False, index=True)
    location = Column(String(200))
    work_location = Column(String(20), default="remote")
    job_type = Column(String(20), default="full_time")
    experience_level = Column(String(20))

    description = Column(String(5000))
    requirements = Column(JSON, default=list)
    responsibilities = Column(JSON, default=list)
    salary_range = Column(String(100))
    salary_min = Column(Integer)
    salary_max = Column(Integer)
    salary_currency = Column(String(3), default="USD")

    source = Column(String(50), index=True)
    source_url = Column(String(1000))
    application_url = Column(String(1000))
    posting_date = Column(DateTime)
    discovered_at = Column(DateTime, default=datetime.utcnow)

    technologies = Column(JSON, default=list)
    tags = Column(JSON, default=list)

    is_remote_friendly = Column(Boolean, default=True)
    us_citizenship_required = Column(Boolean, default=False)
    security_clearance_required = Column(Boolean, default=False)
    clearance_level = Column(String(50))

    company_size = Column(String(50))
    company_industry = Column(String(100))
    company_rating = Column(Float)

    hash_id = Column(String(16), index=True, unique=True)

    # Store additional raw data (sanitized)
    raw_data_hash = Column(String(64))

    def to_model(self) -> JobLead:
        """Convert to Pydantic model."""
        return JobLead(
            id=UUID(self.id),
            title=self.title,
            company=self.company,
            location=self.location,
            work_location=WorkLocation(self.work_location),
            job_type=JobType(self.job_type),
            experience_level=ExperienceLevel(self.experience_level)
            if self.experience_level
            else None,
            description=self.description,
            requirements=self.requirements,
            responsibilities=self.responsibilities,
            salary_range=self.salary_range,
            salary_min=self.salary_min,
            salary_max=self.salary_max,
            salary_currency=self.salary_currency,
            source=LeadSource(self.source),
            source_url=self.source_url,
            application_url=self.application_url,
            posting_date=self.posting_date,
            discovered_at=self.discovered_at,
            technologies=self.technologies,
            tags=self.tags,
            is_remote_friendly=self.is_remote_friendly,
            us_citizenship_required=self.us_citizenship_required,
            security_clearance_required=self.security_clearance_required,
            clearance_level=self.clearance_level,
            company_size=self.company_size,
            company_industry=self.company_industry,
            company_rating=self.company_rating,
            hash_id=self.hash_id,
        )

    @classmethod
    def from_model(cls, lead: JobLead) -> "JobLeadModel":
        """Create from Pydantic model."""
        return cls(
            id=str(lead.id),
            title=lead.title,
            company=lead.company,
            location=lead.location,
            work_location=lead.work_location.value,
            job_type=lead.job_type.value,
            experience_level=lead.experience_level.value if lead.experience_level else None,
            description=lead.description,
            requirements=lead.requirements,
            responsibilities=lead.responsibilities,
            salary_range=lead.salary_range,
            salary_min=lead.salary_min,
            salary_max=lead.salary_max,
            salary_currency=lead.salary_currency,
            source=lead.source.value,
            source_url=lead.source_url,
            application_url=lead.application_url,
            posting_date=lead.posting_date,
            discovered_at=lead.discovered_at,
            technologies=lead.technologies,
            tags=lead.tags,
            is_remote_friendly=lead.is_remote_friendly,
            us_citizenship_required=lead.us_citizenship_required,
            security_clearance_required=lead.security_clearance_required,
            clearance_level=lead.clearance_level,
            company_size=lead.company_size,
            company_industry=lead.company_industry,
            company_rating=lead.company_rating,
            hash_id=lead.hash_id,
        )


class DatabaseManager:
    """Manager for database operations with PII protection."""

    def __init__(self):
        self.settings = get_settings()
        self.engine = create_engine(
            self.settings.effective_db_url,
            echo=self.settings.debug,
            pool_pre_ping=True,
        )
        self.Session = sessionmaker(bind=self.engine)
        self.logger = structlog.get_logger()

        # Ensure tables exist
        Base.metadata.create_all(self.engine)

    def save_leads(self, leads: list[JobLead]) -> int:
        """Save leads to database, skipping duplicates."""
        saved = 0
        skipped = 0

        with self.Session() as session:
            for lead in leads:
                # Check for duplicate by hash
                existing = session.query(JobLeadModel).filter_by(hash_id=lead.hash_id).first()

                if existing:
                    skipped += 1
                    continue

                # Compute hash if not present
                if not lead.hash_id:
                    lead.hash_id = lead.compute_hash()

                db_lead = JobLeadModel.from_model(lead)
                session.add(db_lead)
                saved += 1

            session.commit()

        self.logger.info("leads_saved", saved=saved, skipped=skipped)
        return saved

    def get_leads(
        self,
        source: LeadSource | None = None,
        since: datetime | None = None,
        limit: int = 100,
    ) -> list[JobLead]:
        """Retrieve leads from database."""
        with self.Session() as session:
            query = session.query(JobLeadModel)

            if source:
                query = query.filter_by(source=source.value)

            if since:
                query = query.filter(JobLeadModel.discovered_at >= since)

            query = query.order_by(JobLeadModel.discovered_at.desc())
            query = query.limit(limit)

            return [lead.to_model() for lead in query.all()]

    def get_lead_by_hash(self, hash_id: str) -> JobLead | None:
        """Get a lead by its hash."""
        with self.Session() as session:
            db_lead = session.query(JobLeadModel).filter_by(hash_id=hash_id).first()
            return db_lead.to_model() if db_lead else None

    def get_stats(self) -> dict[str, Any]:
        """Get database statistics."""
        with self.Session() as session:
            total = session.query(JobLeadModel).count()

            source_counts = {}
            for source in LeadSource:
                count = session.query(JobLeadModel).filter_by(source=source.value).count()
                if count > 0:
                    source_counts[source.value] = count

            recent = (
                session.query(JobLeadModel)
                .filter(
                    JobLeadModel.discovered_at
                    >= datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
                )
                .count()
            )

            return {
                "total_leads": total,
                "source_breakdown": source_counts,
                "discovered_today": recent,
            }

    def clear_old_leads(self, days: int = 90) -> int:
        """Clear leads older than specified days."""
        cutoff = datetime.utcnow() - __import__("datetime").timedelta(days=days)

        with self.Session() as session:
            result = (
                session.query(JobLeadModel).filter(JobLeadModel.discovered_at < cutoff).delete()
            )
            session.commit()

        self.logger.info("old_leads_cleared", count=result, days=days)
        return result
