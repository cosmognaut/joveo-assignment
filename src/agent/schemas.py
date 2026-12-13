from typing import Literal
from pydantic import BaseModel, Field

type DatePosted = Literal["today", "3days", "week", "month", "all"] # official allowed values for JSearch
type WorkMode = Literal["remote", "hybrid", "onsite", "any", "unspecified"]
type Clarification = dict[str, str]

class IntakeAssessment(BaseModel):
    """
    Schema for the LLM's assessment on the intake.
    """
    is_ambiguous: bool = False
    clarifying_questions: list[str] = Field(default_factory=list) # separate list for each instance, not shared.
    assumptions: list[str] = Field(default_factory=list) # LLM's own assumptions


class SearchPlan(BaseModel):
    """
    Schema for the LLM's search plan, executed after intake assessment and clarifications.
    """
    title_variants: list[str] = Field(default_factory=list) # job title variants
    country_code: str = "us"
    local_currency: str = "USD" # ISO-4217 currency inferred by the LLM for country_code
    location_query: str = ""
    date_posted: DatePosted = "month"
    target_count: int = 20
    work_from_home: bool = False
    rationale: str = ""
    resolved_role: str = ""
    resolved_location: str = ""
    resolved_seniority: str = ""
    resolved_work_mode: WorkMode = "unspecified"


class JobPosting(BaseModel):
    """
    Schema for a single job posting on JSearch, normalised from real API responses.
    This is what's fed downstream to every other module instead of touching the actual JSearch responses.
    """
    id: str
    title: str
    location: str
    company: str
    created_at: str | None = None
    is_remote: bool | None = None
    employment_types: list[str] = Field(default_factory=list)
    salary_min: float | None = None
    salary_max: float | None = None
    salary_period: Literal["annual", "monthly", "weekly", "daily", "hourly", "unknown"] = "unknown"
    salary_string: str | None = None
    currency: str | None = None
    country: str | None = None
    currency_inferred: bool = False # if currency has been inferred from SearchPlan.local_currency
    salary_extracted_from_text: bool = False # true when salary range was conservatively extracted from description text
    publisher: str | None = None
    highlights: dict[str, list[str]] = Field(default_factory=dict)
    benefits: list[str] = Field(default_factory=list)
    description: str = ""
    url: str | None = None


class PostingAnalysis(BaseModel):
    """
    Schema for the LLM's verdict of one single job posting, used inside analyse_batch (see ./graph.py) for batch analysis of 10 such posts, for example.
    """
    id: str
    relevant: bool = True
    skills: list[str] = Field(default_factory=list)


class BatchAnalysisResult(BaseModel):
    """
    Schema for the result of a batch analysis of job posts by an LLM.
    """
    items: list[PostingAnalysis] = Field(default_factory=list)


class BriefInsight(BaseModel):
    """
    Schema for the LLM's insight section in the final brief.
    """
    claim: str # a claim, for ex. "Svelte is a more valuable skill in Bay Area than React"
    basis: Literal["volume", "pay"] = "volume" # basis for a confidence score, which is computed determinstically in ./stats.py
    evidence_count: int = 0 # evidence count for the claim


class MarketBrief(BaseModel):
    """
    Schema for the LLM's final draft for the brief. 
    These contain all fields that are supplied by the LLM. The final brief uses this schema, as well as ComputedStats for a complete picture.
    """
    role: str
    location: str
    summary: str
    recommended_job_title: str = ""
    insights: list[BriefInsight] = Field(default_factory=list)
    hiring_outlook: Literal["Favourable", "Competitive", "Hard to fill"] = "Competitive" # the LLM infers this from employer concentration, posting recency, and skill specificity rather than true applicant counts
    hiring_outlook_reason: str = ""


class NamedCount(BaseModel):
    """
    Schema for the counts, named by category (ex. top employers, skills, etc.).
    """
    name: str
    count: int


class RecencyCounts(BaseModel):
    """
    Schema for the recency counts for postings.
    """
    days_0_7: int = 0
    days_8_14: int = 0
    days_15_30: int = 0
    older_than_30d: int = 0
    unknown: int = 0


class ComputedStats(BaseModel):
    """
    Schema for statistics computed determinstically that are presented in the final brief.
    See ./stats.py for more details.
    """
    total_fetched: int = 0
    relevant_count: int = 0 # relevance is determined via an LLM.
    recency: RecencyCounts = Field(default_factory=RecencyCounts)
    top_employers: list[NamedCount] = Field(default_factory=list)
    publishers: list[NamedCount] = Field(default_factory=list)
    disclosed_count: int = 0
    disclosure_rate: float = 0.0
    median: float | None = None
    p25: float | None = None
    p75: float | None = None
    currency_inferred: bool = False
    outliers_dropped: int = 0
    top_skills: list[NamedCount] = Field(default_factory=list)
    top_benefits: list[NamedCount] = Field(default_factory=list)
    volume_confidence: Literal["High", "Medium", "Low"] = "Low"
    pay_confidence: Literal["High", "Medium", "Low"] = "Low"
    target_currency: str = "USD"
    assumptions: list[str] = Field(default_factory=list)
