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
from job_hound.feedback.models import ReviewVerdict, ReviewCriteria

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


class JobReviewModel(Base):
    """SQLAlchemy model for job reviews."""

    __tablename__ = "job_reviews"

    id = Column(String(36), primary_key=True)
    job_id = Column(String(36), index=True, nullable=False)
    verdict = Column(String(10), nullable=False)  # pass, fail, skip
    criteria = Column(JSON, default=list)  # List of criteria tags
    notes = Column(String(2000))
    reviewed_at = Column(DateTime, default=datetime.utcnow)
    reviewer_context = Column(JSON, default=dict)
    extracted_features = Column(JSON, default=dict)


class LearnedPatternModel(Base):
    """SQLAlchemy model for learned patterns."""

    __tablename__ = "learned_patterns"

    id = Column(String(36), primary_key=True)
    pattern_type = Column(String(10), nullable=False)  # positive, negative
    feature_type = Column(String(50), nullable=False)  # technology, company, etc.
    feature_value = Column(String(200), nullable=False, index=True)
    confidence = Column(Float, default=0.0)
    support = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_updated = Column(DateTime, default=datetime.utcnow)
    example_review_ids = Column(JSON, default=list)

    __table_args__ = (
        # Composite index for quick pattern lookups
        {"sqlite_autoincrement": True},
    )


class CompanyRatingModel(Base):
    """SQLAlchemy model for company ratings."""

    __tablename__ = "company_ratings"

    company_name = Column(String(200), primary_key=True)
    overall_rating = Column(Float, default=0.0)
    rating_compensation = Column(Float)
    rating_culture = Column(Float)
    rating_growth = Column(Float)
    rating_remote_friendly = Column(Float)
    review_count = Column(Integer, default=0)
    pass_count = Column(Integer, default=0)
    fail_count = Column(Integer, default=0)
    notes = Column(String(2000))
    tags = Column(JSON, default=list)
    first_seen = Column(DateTime, default=datetime.utcnow)
    last_reviewed = Column(DateTime)


class UserPreferencesModel(Base):
    """SQLAlchemy model for user preferences."""

    __tablename__ = "user_preferences"

    id = Column(String(36), primary_key=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    preferred_salary_min = Column(Integer)
    preferred_salary_max = Column(Integer)
    salary_importance = Column(Float, default=0.5)
    liked_technologies = Column(JSON, default=list)
    disliked_technologies = Column(JSON, default=list)
    liked_company_types = Column(JSON, default=list)
    disliked_company_types = Column(JSON, default=list)
    liked_companies = Column(JSON, default=list)
    disliked_companies = Column(JSON, default=list)
    liked_titles = Column(JSON, default=list)
    disliked_titles = Column(JSON, default=list)
    liked_keywords = Column(JSON, default=list)
    disliked_keywords = Column(JSON, default=list)
    deal_breakers = Column(JSON, default=list)
    weights = Column(JSON, default=dict)


# Import feedback models for conversion
from job_hound.feedback.models import (
    JobReview,
    LearnedPattern,
    CompanyRating,
    UserPreferences,
    ReviewVerdict,
)


class FeedbackDatabaseManager(DatabaseManager):
    """Extended database manager with feedback/review methods."""

    def __init__(self):
        super().__init__()
        # Ensure feedback tables exist
        Base.metadata.create_all(self.engine)

    # ========== Review Methods ==========

    def save_review(self, review: JobReview) -> None:
        """Save a job review to database."""
        with self.Session() as session:
            db_review = JobReviewModel(
                id=str(review.id),
                job_id=str(review.job_id),
                verdict=review.verdict.value,
                criteria=[c.value for c in review.criteria],
                notes=review.notes,
                reviewed_at=review.reviewed_at,
                reviewer_context=review.reviewer_context,
                extracted_features=review.extracted_features,
            )
            session.add(db_review)
            session.commit()
            self.logger.info("review_saved", review_id=str(review.id), verdict=review.verdict.value)

    def get_reviews(
        self,
        verdict: ReviewVerdict | None = None,
        since: datetime | None = None,
        limit: int = 100,
    ) -> list[JobReview]:
        """Get reviews from database."""
        with self.Session() as session:
            query = session.query(JobReviewModel)

            if verdict:
                query = query.filter_by(verdict=verdict.value)
            if since:
                query = query.filter(JobReviewModel.reviewed_at >= since)

            query = query.order_by(JobReviewModel.reviewed_at.desc())
            query = query.limit(limit)

            return [self._review_to_model(r) for r in query.all()]

    def get_review_for_job(self, job_id: UUID) -> JobReview | None:
        """Get review for a specific job."""
        with self.Session() as session:
            db_review = session.query(JobReviewModel).filter_by(job_id=str(job_id)).first()
            return self._review_to_model(db_review) if db_review else None

    def _review_to_model(self, db_review: JobReviewModel) -> JobReview:
        """Convert DB review to Pydantic model."""
        return JobReview(
            id=UUID(db_review.id),
            job_id=UUID(db_review.job_id),
            verdict=ReviewVerdict(db_review.verdict),
            criteria=[ReviewCriteria(c) for c in db_review.criteria],
            notes=db_review.notes,
            reviewed_at=db_review.reviewed_at,
            reviewer_context=db_review.reviewer_context,
            extracted_features=db_review.extracted_features,
        )

    # ========== Pattern Methods ==========

    def save_pattern(self, pattern: LearnedPattern) -> None:
        """Save or update a learned pattern."""
        with self.Session() as session:
            # Check if pattern already exists
            existing = (
                session.query(LearnedPatternModel)
                .filter_by(
                    pattern_type=pattern.pattern_type,
                    feature_type=pattern.feature_type,
                    feature_value=pattern.feature_value,
                )
                .first()
            )

            if existing:
                existing.confidence = pattern.confidence
                existing.support = pattern.support
                existing.last_updated = datetime.utcnow()
                existing.example_review_ids = [str(rid) for rid in pattern.example_review_ids]
            else:
                db_pattern = LearnedPatternModel(
                    id=str(pattern.id),
                    pattern_type=pattern.pattern_type,
                    feature_type=pattern.feature_type,
                    feature_value=pattern.feature_value,
                    confidence=pattern.confidence,
                    support=pattern.support,
                    created_at=pattern.created_at,
                    last_updated=pattern.last_updated,
                    example_review_ids=[str(rid) for rid in pattern.example_review_ids],
                )
                session.add(db_pattern)

            session.commit()

    def get_patterns(
        self,
        pattern_type: str | None = None,
        feature_type: str | None = None,
        min_confidence: float = 0.0,
    ) -> list[LearnedPattern]:
        """Get learned patterns from database."""
        with self.Session() as session:
            query = session.query(LearnedPatternModel)

            if pattern_type:
                query = query.filter_by(pattern_type=pattern_type)
            if feature_type:
                query = query.filter_by(feature_type=feature_type)
            query = query.filter(LearnedPatternModel.confidence >= min_confidence)

            return [self._pattern_to_model(p) for p in query.all()]

    def _pattern_to_model(self, db_pattern: LearnedPatternModel) -> LearnedPattern:
        """Convert DB pattern to Pydantic model."""
        return LearnedPattern(
            id=UUID(db_pattern.id),
            pattern_type=db_pattern.pattern_type,
            feature_type=db_pattern.feature_type,
            feature_value=db_pattern.feature_value,
            confidence=db_pattern.confidence,
            support=db_pattern.support,
            created_at=db_pattern.created_at,
            last_updated=db_pattern.last_updated,
            example_review_ids=[UUID(rid) for rid in db_pattern.example_review_ids],
        )

    # ========== Company Rating Methods ==========

    def get_company_rating(self, company_name: str) -> CompanyRating | None:
        """Get rating for a company."""
        with self.Session() as session:
            db_rating = (
                session.query(CompanyRatingModel).filter_by(company_name=company_name).first()
            )
            return self._company_rating_to_model(db_rating) if db_rating else None

    def update_company_rating(self, company_name: str, verdict: ReviewVerdict) -> None:
        """Update company rating based on a review."""
        with self.Session() as session:
            db_rating = (
                session.query(CompanyRatingModel).filter_by(company_name=company_name).first()
            )

            if not db_rating:
                db_rating = CompanyRatingModel(
                    company_name=company_name,
                    review_count=0,
                    pass_count=0,
                    fail_count=0,
                )
                session.add(db_rating)

            db_rating.review_count = (db_rating.review_count or 0) + 1
            if verdict == ReviewVerdict.PASS:
                db_rating.pass_count += 1
            elif verdict == ReviewVerdict.FAIL:
                db_rating.fail_count += 1

            # Recalculate overall rating (0-5 scale)
            if db_rating.review_count > 0:
                pass_rate = db_rating.pass_count / db_rating.review_count
                db_rating.overall_rating = pass_rate * 5

            db_rating.last_reviewed = datetime.utcnow()
            session.commit()

    def _company_rating_to_model(self, db_rating: CompanyRatingModel) -> CompanyRating:
        """Convert DB company rating to Pydantic model."""
        return CompanyRating(
            company_name=db_rating.company_name,
            overall_rating=db_rating.overall_rating,
            rating_compensation=db_rating.rating_compensation,
            rating_culture=db_rating.rating_culture,
            rating_growth=db_rating.rating_growth,
            rating_remote_friendly=db_rating.rating_remote_friendly,
            review_count=db_rating.review_count,
            pass_count=db_rating.pass_count,
            fail_count=db_rating.fail_count,
            notes=db_rating.notes,
            tags=db_rating.tags,
            first_seen=db_rating.first_seen,
            last_reviewed=db_rating.last_reviewed,
        )

    # ========== User Preferences Methods ==========

    def get_user_preferences(self) -> UserPreferences:
        """Get user preferences (creates default if none exist)."""
        with self.Session() as session:
            db_prefs = session.query(UserPreferencesModel).first()

            if not db_prefs:
                return UserPreferences()

            return self._preferences_to_model(db_prefs)

    def update_user_preferences(self, preferences: UserPreferences) -> None:
        """Update user preferences."""
        with self.Session() as session:
            db_prefs = session.query(UserPreferencesModel).first()

            if not db_prefs:
                db_prefs = UserPreferencesModel(id=str(preferences.id))
                session.add(db_prefs)

            db_prefs.preferred_salary_min = preferences.preferred_salary_min
            db_prefs.preferred_salary_max = preferences.preferred_salary_max
            db_prefs.salary_importance = preferences.salary_importance
            db_prefs.liked_technologies = preferences.liked_technologies
            db_prefs.disliked_technologies = preferences.disliked_technologies
            db_prefs.liked_company_types = preferences.liked_company_types
            db_prefs.disliked_company_types = preferences.disliked_company_types
            db_prefs.liked_companies = preferences.liked_companies
            db_prefs.disliked_companies = preferences.disliked_companies
            db_prefs.liked_titles = preferences.liked_titles
            db_prefs.disliked_titles = preferences.disliked_titles
            db_prefs.liked_keywords = preferences.liked_keywords
            db_prefs.disliked_keywords = preferences.disliked_keywords
            db_prefs.deal_breakers = preferences.deal_breakers
            db_prefs.weights = preferences.weights
            db_prefs.updated_at = datetime.utcnow()

            session.commit()

    def _preferences_to_model(self, db_prefs: UserPreferencesModel) -> UserPreferences:
        """Convert DB preferences to Pydantic model."""
        return UserPreferences(
            id=UUID(db_prefs.id),
            updated_at=db_prefs.updated_at,
            preferred_salary_min=db_prefs.preferred_salary_min,
            preferred_salary_max=db_prefs.preferred_salary_max,
            salary_importance=db_prefs.salary_importance,
            liked_technologies=db_prefs.liked_technologies,
            disliked_technologies=db_prefs.disliked_technologies,
            liked_company_types=db_prefs.liked_company_types,
            disliked_company_types=db_prefs.disliked_company_types,
            liked_companies=db_prefs.liked_companies,
            disliked_companies=db_prefs.disliked_companies,
            liked_titles=db_prefs.liked_titles,
            disliked_titles=db_prefs.disliked_titles,
            liked_keywords=db_prefs.liked_keywords,
            disliked_keywords=db_prefs.disliked_keywords,
            deal_breakers=db_prefs.deal_breakers,
            weights=db_prefs.weights,
        )

    def get_review_stats(self) -> dict[str, Any]:
        """Get review statistics."""
        with self.Session() as session:
            total_reviews = session.query(JobReviewModel).count()
            pass_count = session.query(JobReviewModel).filter_by(verdict="pass").count()
            fail_count = session.query(JobReviewModel).filter_by(verdict="fail").count()
            skip_count = session.query(JobReviewModel).filter_by(verdict="skip").count()

            pattern_count = session.query(LearnedPatternModel).count()
            company_count = session.query(CompanyRatingModel).count()

            return {
                "total_reviews": total_reviews,
                "pass_count": pass_count,
                "fail_count": fail_count,
                "skip_count": skip_count,
                "learned_patterns": pattern_count,
                "rated_companies": company_count,
            }


# Replace the old DatabaseManager with FeedbackDatabaseManager
DatabaseManager = FeedbackDatabaseManager
