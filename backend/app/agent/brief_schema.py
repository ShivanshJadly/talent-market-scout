from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, Field, HttpUrl, NonNegativeInt, PositiveFloat, model_validator

from .assessment import NonBlank
from .state import Confidence, Outlook

Category = Literal["Demand", "Compensation", "Skills"]


class SourcePosting(BaseModel):
    id: NonBlank
    title: NonBlank
    url: HttpUrl | None
    employer: str
    posted_on: date | None
    pay_disclosed: bool
    annual_pay: PositiveFloat | None


class Insight(BaseModel):
    category: Category
    title: NonBlank
    finding: NonBlank
    metrics: dict[str, int | float | str]
    confidence: Confidence
    supporting_postings: NonNegativeInt
    coverage: float = Field(ge=0, le=1)
    evidence_reason: NonBlank
    posting_ids: list[NonBlank]

    @model_validator(mode="after")
    def check_support(self) -> Self:
        if self.supporting_postings != len(self.posting_ids) or len(self.posting_ids) != len(set(self.posting_ids)):
            raise ValueError("Supporting count must match unique posting IDs")
        return self


class SalaryBand(BaseModel):
    currency: NonBlank
    period: Literal["annual"] = "annual"
    lower: PositiveFloat
    upper: PositiveFloat

    @model_validator(mode="after")
    def check_order(self) -> Self:
        if self.lower > self.upper:
            raise ValueError("Salary band must be ordered")
        return self


class Recommendations(BaseModel):
    job_title: NonBlank
    salary_band: SalaryBand | None
    salary_note: NonBlank
    leading_skills: list[NonBlank] = Field(max_length=3)
    skills_note: NonBlank | None = None


class HiringOutlook(BaseModel):
    rating: Outlook
    reason: NonBlank
    provisional: bool


class ClarificationNote(BaseModel):
    question: NonBlank
    answer: NonBlank


class RunNotes(BaseModel):
    request: NonBlank
    clarifications: list[ClarificationNote]
    raw_postings: NonNegativeInt
    postings_analyzed: NonNegativeInt
    target_postings: NonNegativeInt
    search_retries: NonNegativeInt
    insufficient_data: bool
    collection_interrupted: bool = False
    assumptions: list[str]
    errors: list[str]


class MarketBrief(BaseModel):
    role: NonBlank
    location: NonBlank
    as_of: date
    summary: list[NonBlank] = Field(min_length=2, max_length=3)
    insights: list[Insight] = Field(min_length=1)
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    run_notes: RunNotes
    sources: list[SourcePosting]

    @model_validator(mode="after")
    def check_source_references(self) -> Self:
        source_ids = {source.id for source in self.sources}
        if len(source_ids) != len(self.sources) or len(self.sources) != self.run_notes.postings_analyzed:
            raise ValueError("Source IDs must be unique and match the analysis count")
        if any(not set(insight.posting_ids) <= source_ids for insight in self.insights):
            raise ValueError("Insight evidence must reference a source in the brief")
        return self
