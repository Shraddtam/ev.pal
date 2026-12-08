from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ScenarioCreateRequest(BaseModel):
    tab: Literal["tco", "soh", "recommender", "policy", "range"]
    name: str = Field(min_length=1, max_length=120)
    inputs: dict = Field(default_factory=dict)
    outputs: dict = Field(default_factory=dict)
    model_version: str | None = Field(default=None, max_length=120)


class ScenarioOut(BaseModel):
    id: int
    tab: str
    name: str
    inputs: dict
    outputs: dict
    model_version: str | None = None
    created_at: datetime
