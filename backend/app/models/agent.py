from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AgentQueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2_000)
    context: dict[str, Any] = Field(default_factory=dict, description="Optional user workspace/location context")
    max_steps: int = Field(default=5, ge=1, le=8)
    conversation_id: str | None = Field(default=None, max_length=36, description="Optional persistent conversation ID")


class ToolCallTrace(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    duration_ms: float
    ok: bool = True
    summary: str


class GroundingReport(BaseModel):
    grounded: bool = True
    verified_numbers_count: int = 0
    ungrounded_numbers: list[str] = Field(default_factory=list)
    note: str = ""


class AgentQueryResponse(BaseModel):
    answer: str
    model: str
    specialist: str = "general_advisor"
    conversation_id: str | None = None
    tool_calls: list[ToolCallTrace] = Field(default_factory=list)
    structured_results: dict[str, Any] = Field(default_factory=dict)
    grounding_report: GroundingReport = Field(default_factory=GroundingReport)


class ConfirmDispatchRequest(BaseModel):
    issue_id: int
    channel: str = "smtp_email"
    recipient_contact: str
    recipient_name: str | None = None
    subject: str | None = None
    message_body: str | None = None
    custom_note: str | None = None


class AgentMessageOut(BaseModel):
    id: int
    role: str
    content: str
    specialist: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    grounding_report: dict[str, Any] | None = None
    created_at: datetime | None = None


class AgentConversationSummaryOut(BaseModel):
    id: str
    title: str
    workspace_mode: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AgentConversationDetailOut(AgentConversationSummaryOut):
    messages: list[AgentMessageOut] = Field(default_factory=list)
