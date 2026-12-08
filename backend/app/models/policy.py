from typing import Literal

from pydantic import BaseModel, Field


class PolicyQuestionRequest(BaseModel):
    question: str = Field(min_length=3)
    top_k: int = Field(default=3, ge=1, le=10)
    state_filter: str | None = Field(default=None, description="Optional state name filter/boost")
    collection: Literal["policy", "manuals", "all"] = Field(
        default="policy",
        description="Corpus collection: policy, manuals, or all",
    )
    rerank: bool = Field(default=False, description="Optional LLM/semantic re-ranking of top-10 RRF candidates")
    synthesize: bool = Field(default=False, description="Optional grounded summary via Gemini over retrieved chunks")


class PolicySource(BaseModel):
    text: str
    section: str | None = None
    collection: str = "policy"
    source_document: str
    source_filename: str
    last_verified: str
    disclaimer: str
    relevance_score: float


class PolicyAnswerResponse(BaseModel):
    query: str
    answer_found: bool
    answer: str
    collection: str = "policy"
    retrieval_mode: str = "hybrid_rrf_dense"
    reranked: bool = False
    synthesized: bool = False
    sources: list[PolicySource]


class PolicyEligibilityRequest(BaseModel):
    state: str = Field(min_length=2)
    vehicle_type: Literal["car", "two_wheeler", "three_wheeler"] = "car"
    body_type: str = Field(default="SUV", min_length=1)
    buyer_category: Literal["individual", "commercial", "fleet"] = "individual"
    ex_showroom_price_inr: float = Field(gt=0)
    battery_kwh: float = Field(gt=0, le=300)
    model_id: str | None = None
    has_old_vehicle_to_scrap: bool = False


class EligibilityRuleResult(BaseModel):
    rule_name: str
    status: Literal["eligible", "ineligible", "advisory"]
    amount_inr: float | None = None
    reason: str
    source_reference: str


class PolicyEligibilityResponse(BaseModel):
    state: str
    vehicle_type: str
    body_type: str
    buyer_category: str
    eligible_central: bool
    central_subsidy_inr: float
    eligible_state: bool
    state_subsidy_inr: float
    total_estimated_subsidy_inr: float
    effective_price_after_subsidy_inr: float
    rules_evaluated: list[EligibilityRuleResult]
    is_illustrative: bool = True
    disclaimer: str
