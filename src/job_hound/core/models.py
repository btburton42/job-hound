"""Data models for job leads and pipeline operations."""

from datetime import datetime
from enum import Enum, auto
from typing import Any, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, field_validator


class JobType(str, Enum):
    """Types of job arrangements."""

    FULL_TIME = "full_time"
    CONTRACT = "contract"
    PART_TIME = "part_time"
    FREELANCE = "freelance"


class WorkLocation(str, Enum):
    """Work location arrangements."""

    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"


class ExperienceLevel(str, Enum):
    """Experience level requirements."""

    ENTRY = "entry"
    MID = "mid"
    SENIOR = "senior"
    STAFF = "staff"
    PRINCIPAL = "principal"
    EXECUTIVE = "executive"


class LeadSource(str, Enum):
    """Source of the job lead."""

    LINKEDIN = "linkedin"
    INDEED = "indeed"
    GLASSDOOR = "glassdoor"
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    ANGELLIST = "angellist"
    WELLFOUND = "wellfound"
    REMOTIVE = "remotive"
    WE_WORK_REMOTELY = "we_work_remotely"
    REMOTE_CO = "remote_co"
    HACKER_NEWS = "hacker_news"
    GITHUB_JOBS = "github_jobs"
    COMPANY_SITE = "company_site"
    REFERRAL = "referral"
    # Civic tech / Government
    GOVERNMENT = "government"
    USAJOBS = "usajobs"
    # Nonprofit
    NONPROFIT = "nonprofit"
    IDEALIST = "idealist"
    # Startup / VC
    STARTUP = "startup"
    YCOMBINATOR = "ycombinator"
    WELLFOUND_ANGEL = "wellfound"
    SCITECH_VC = "scitech_vc"
    OTHER = "other"


class JobLead(BaseModel):
    """Core model representing a job lead."""

    id: UUID = Field(default_factory=uuid4)
    title: str
    company: str
    location: str = ""
    work_location: WorkLocation = WorkLocation.REMOTE
    job_type: JobType = JobType.FULL_TIME
    experience_level: Optional[ExperienceLevel] = None

    description: str = ""
    requirements: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    salary_range: Optional[str] = None
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    salary_currency: str = "USD"

    source: LeadSource = LeadSource.OTHER
    source_url: str = ""
    application_url: str = ""
    posting_date: Optional[datetime] = None
    discovered_at: datetime = Field(default_factory=datetime.utcnow)

    technologies: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)

    is_remote_friendly: bool = True
    us_citizenship_required: bool = False
    security_clearance_required: bool = False
    clearance_level: Optional[str] = None

    company_size: Optional[str] = None
    company_industry: Optional[str] = None
    company_rating: Optional[float] = None

    raw_data: dict[str, Any] = Field(default_factory=dict, exclude=True)
    hash_id: Optional[str] = None

    @field_validator("technologies", "tags", "requirements", "responsibilities", mode="before")
    @classmethod
    def ensure_list(cls, v: Any) -> list[str]:
        """Ensure field is a list."""
        if v is None:
            return []
        if isinstance(v, str):
            return [v]
        return list(v)

    def compute_hash(self) -> str:
        """Compute a unique hash for deduplication."""
        import xxhash

        content = f"{self.title}|{self.company}|{self.description[:200]}"
        return xxhash.xxh64(content.encode()).hexdigest()


class PipelineStage(str, Enum):
    """Stages of the pipeline processing."""

    DISCOVERY = "discovery"
    NORMALIZATION = "normalization"
    ENRICHMENT = "enrichment"
    DEDUPLICATION = "deduplication"
    FILTERING = "filtering"
    EXPORT = "export"


class PipelineContext(BaseModel):
    """Context object passed through pipeline stages."""

    run_id: UUID = Field(default_factory=uuid4)
    started_at: datetime = Field(default_factory=datetime.utcnow)
    current_stage: Optional[str] = None

    leads: list[JobLead] = Field(default_factory=list)
    filtered_leads: list[JobLead] = Field(default_factory=list)
    deduplicated_count: int = 0

    config: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)

    errors: list[dict[str, Any]] = Field(default_factory=list)

    def add_error(
        self, stage: PipelineStage | str, error: Exception, context: dict | None = None
    ) -> None:
        """Add an error to the context."""
        stage_value = stage.value if isinstance(stage, PipelineStage) else stage
        self.errors.append(
            {
                "stage": stage_value,
                "error": str(error),
                "type": type(error).__name__,
                "context": context or {},
                "timestamp": datetime.utcnow().isoformat(),
            }
        )


class FilterCriteria(BaseModel):
    """Criteria for filtering job leads."""

    min_salary: Optional[int] = None
    max_salary: Optional[int] = None
    required_technologies: list[str] = Field(default_factory=list)
    excluded_technologies: list[str] = Field(default_factory=list)
    work_locations: list[WorkLocation] = Field(default_factory=list)
    job_types: list[JobType] = Field(default_factory=list)
    experience_levels: list[ExperienceLevel] = Field(default_factory=list)

    require_salary_info: bool = False
    remote_only: bool = True
    us_citizenship_ok: bool = True
    clearance_ok: bool = False

    company_size_min: Optional[int] = None
    company_size_max: Optional[int] = None

    def matches(self, lead: JobLead) -> bool:
        """Check if a lead matches the criteria."""
        if self.remote_only and lead.work_location != WorkLocation.REMOTE:
            return False

        if self.min_salary and lead.salary_min and lead.salary_min < self.min_salary:
            return False

        if self.max_salary and lead.salary_max and lead.salary_max > self.max_salary:
            return False

        if self.work_locations and lead.work_location not in self.work_locations:
            return False

        if self.job_types and lead.job_type not in self.job_types:
            return False

        if self.experience_levels and lead.experience_level not in self.experience_levels:
            return False

        if self.required_technologies:
            lead_techs = {t.lower() for t in lead.technologies}
            if not all(req.lower() in lead_techs for req in self.required_technologies):
                return False

        if self.excluded_technologies:
            lead_techs = {t.lower() for t in lead.technologies}
            if any(exc.lower() in lead_techs for exc in self.excluded_technologies):
                return False

        if self.require_salary_info and not (lead.salary_min or lead.salary_max):
            return False

        if not self.us_citizenship_ok and lead.us_citizenship_required:
            return False

        if not self.clearance_ok and lead.security_clearance_required:
            return False

        return True
