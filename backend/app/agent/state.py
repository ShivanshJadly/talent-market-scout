"""Checkpoint data uses plain dictionaries so it can round-trip through SQLite."""

from operator import add
from typing import Annotated, Literal, NotRequired, TypedDict


class ScoutInput(TypedDict):
    request: str
    review_plan: NotRequired[bool]
    preferred_currency: NotRequired[str | None]


class HiringDetails(TypedDict, total=False):
    role: str
    location: str
    seniority: str
    work_mode: str
    currency: str


class Clarification(TypedDict):
    question: str
    answer: str


class SearchPlan(TypedDict):
    titles: list[str]
    location: str
    country: str
    days_back: int
    target_count: int
    radius_km: NotRequired[int | None]
    fixed_days_back: NotRequired[bool]
    fixed_radius: NotRequired[bool]


class Posting(TypedDict):
    id: str
    title: str
    description: str
    employer: str
    location: str
    url: str
    posted_at: str
    salary_min: float | None
    salary_max: float | None
    currency: str | None
    pay_period: str | None
    salary_predicted: bool | None


class FilterCounts(TypedDict):
    unusable: int
    unrelated: int
    duplicate: int
    missing_salary: int


class BatchResult(TypedDict):
    skills_by_posting: dict[str, list[str]]
    posting_ids: list[str]
    error: NotRequired[str]


class DemandStats(TypedDict):
    posting_count: int
    employer_counts: dict[str, int]
    posted_last_7_days: int
    posted_last_30_days: int
    named_postings_last_30_days: int
    employers_last_30_days: int
    unknown_posting_dates: int
    oldest_posted_at: str | None
    newest_posted_at: str | None


class CompensationStats(TypedDict):
    disclosed_pay_count: int
    pay_disclosure_rate: float
    salary_sample_count: int
    salary_currency: str | None
    salary_period: Literal["annual"]
    salary_median: float | None
    salary_p25: float | None
    salary_p75: float | None
    annual_pay_by_posting: dict[str, float]


class SkillStats(TypedDict):
    skill_counts: dict[str, int]
    skill_percentages: dict[str, float]
    skill_posting_ids: dict[str, list[str]]
    skills_analyzed_count: int


class MarketStats(DemandStats, CompensationStats, SkillStats):
    pass


Confidence = Literal["High", "Medium", "Low"]
Outlook = Literal["Favourable", "Competitive", "Hard to fill"]


class ConfidenceEvidence(TypedDict):
    supporting_postings: int
    coverage: float
    reason: str


class HiringOutlook(TypedDict):
    rating: Outlook
    reason: str
    provisional: bool


class ScoutState(ScoutInput, total=False):
    details: HiringDetails
    questions: list[str]
    clarifications: list[Clarification]
    plan: SearchPlan
    raw_postings: list[dict[str, object]]
    postings: list[Posting]
    filter_counts: FilterCounts
    retry_count: int
    insufficient_data: bool
    collection_interrupted: bool
    analysis_date: str
    batches: Annotated[list[BatchResult], add]
    stats: MarketStats
    confidence: dict[str, Confidence]
    confidence_evidence: dict[str, ConfidenceEvidence]
    outlook: HiringOutlook
    brief: dict[str, object]
    markdown: str
    errors: list[str]
    assumptions: list[str]
