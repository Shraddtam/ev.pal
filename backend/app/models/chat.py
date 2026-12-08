from typing import Literal

from pydantic import BaseModel, Field


class ChatExplainRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2_000)
    tab: Literal["catalog", "tco", "soh", "recommender", "policy", "range", "my_vehicle"]
    grounded_context: dict = Field(default_factory=dict, description="Form inputs and computed output already shown to the user")


class ChatExplainResponse(BaseModel):
    explanation: str
    provider: str = "gemini"
    model: str
