"""Data models for feedback, reviews, and learned patterns."""

from datetime import datetime
from enum import Enum, auto
from typing import Any, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class ReviewVerdict(str, Enum):
    """Verdict options for job review."""

    PASS = "pass"  # Interested / Good lead
    FAIL = "fail"  # Not interested / Bad lead
    SKIP = "skip"  # Uncertain / Skip for now


class ReviewCriteria(str, Enum):
    """Predefined criteria tags for why a job was passed/failed."""

    # Positive criteria
    GOOD_SALARY = "good_salary"
    INTERESTING_TECH = "interesting_tech"
    GOOD_COMPANY = "good_company"
    REMOTE_FRIENDLY = "remote_friendly"
    CLEARANCE_MATCH = "clearance_match"
    GOVERNMENT_RELATED = "government_related"
    CAREER_GROWTH = "career_growth"
    WORK_LIFE_BALANCE = "work_life_balance"

    # Negative criteria
    LOW_SALARY = "low_salary"
    BAD_TECH_STACK = "bad_tech_stack"
    UNKNOWN_COMPANY = "unknown_company"
    NOT_REMOTE = "not_remote"
    TOO_JUNIOR = "too_junior"
    TOO_SENIOR = "too_senior"
    REQUIRE_ON_CALL = "require_on_call"
    HIGH_TRAVEL = "high_travel"
    BORING_DOMAIN = "boring_domain"
    STARTUP_RISKY = "startup_risky"

    # Neutral/Other
    UNCLEAR_DESCRIPTION = "unclear_description"
    NO_SALARY_INFO = "no_salary_info"


class JobReview(BaseModel):
    """A user review of a job lead."""

    id: UUID = Field(default_factory=uuid4)
    job_id: UUID  # Reference to JobLead

    verdict: ReviewVerdict
    criteria: list[ReviewCriteria] = Field(default_factory=list)
    notes: str = ""  # Free-form notes

    reviewed_at: datetime = Field(default_factory=datetime.utcnow)
    reviewer_context: dict[str, Any] = Field(default_factory=dict)  # e.g., current mood, urgency

    # Extracted features at review time (for learning)
    extracted_features: dict[str, Any] = Field(default_factory=dict)


class LearnedPattern(BaseModel):
    """A pattern learned from user reviews."""

    id: UUID = Field(default_factory=uuid4)

    pattern_type: str  # "positive" or "negative"
    feature_type: str  # "technology", "company", "keyword", "salary_range", etc.
    feature_value: str  # The actual value, e.g., "python", "FAANG", "$150k+"

    confidence: float = Field(ge=0.0, le=1.0)  # 0-1 confidence score
    support: int = 0  # Number of reviews supporting this pattern

    created_at: datetime = Field(default_factory=datetime.utcnow)
    last_updated: datetime = Field(default_factory=datetime.utcnow)

    # Examples that support this pattern
    example_review_ids: list[UUID] = Field(default_factory=list)


class CompanyRating(BaseModel):
    """User's rating of a company based on multiple interactions."""

    company_name: str
    overall_rating: float = Field(ge=0.0, le=5.0)  # 0-5 stars

    # Breakdown
    rating_compensation: Optional[float] = None
    rating_culture: Optional[float] = None
    rating_growth: Optional[float] = None
    rating_remote_friendly: Optional[float] = None

    review_count: int = 0
    pass_count: int = 0
    fail_count: int = 0

    notes: str = ""
    tags: list[str] = Field(default_factory=list)

    first_seen: datetime = Field(default_factory=datetime.utcnow)
    last_reviewed: Optional[datetime] = None


class UserPreferences(BaseModel):
    """Aggregated user preferences learned over time."""

    id: UUID = Field(default_factory=uuid4)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    # Salary preferences
    preferred_salary_min: Optional[int] = None
    preferred_salary_max: Optional[int] = None
    salary_importance: float = 0.5  # 0-1 how important salary is

    # Tech preferences
    liked_technologies: list[str] = Field(default_factory=list)
    disliked_technologies: list[str] = Field(default_factory=list)

    # Company preferences
    liked_company_types: list[str] = Field(default_factory=list)
    disliked_company_types: list[str] = Field(default_factory=list)
    liked_companies: list[str] = Field(default_factory=list)
    disliked_companies: list[str] = Field(default_factory=list)

    # Role preferences
    liked_titles: list[str] = Field(default_factory=list)
    disliked_titles: list[str] = Field(default_factory=list)

    # Keywords in descriptions
    liked_keywords: list[str] = Field(default_factory=list)
    disliked_keywords: list[str] = Field(default_factory=list)

    # Hard requirements (automatic fail if present)
    deal_breakers: list[str] = Field(default_factory=list)

    # Scoring weights for opportunity rating
    weights: dict[str, float] = Field(default_factory=dict)


class FeedConfiguration(BaseModel):
    """Configuration for a job feed source."""

    name: str
    source_type: str  # "remotive", "linkedin", "rss", "api", etc.
    url: Optional[str] = None
    enabled: bool = True

    # Filter parameters for this feed
    keywords: list[str] = Field(default_factory=list)
    excluded_keywords: list[str] = Field(default_factory=list)

    # Reliability tracking
    leads_found: int = 0
    leads_reviewed: int = 0
    pass_rate: float = 0.0  # % of passes vs total reviewed
    last_run: Optional[datetime] = None

    # Custom parameters (API keys, etc.)
    parameters: dict[str, Any] = Field(default_factory=dict)

    notes: str = ""
    tags: list[str] = Field(default_factory=list)
