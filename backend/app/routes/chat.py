"""Optional, grounded explanation endpoint. It never calculates EV values."""

import json

from fastapi import APIRouter

from app.config import settings
from app.models.chat import ChatExplainRequest, ChatExplainResponse
from app.services.llm_client import get_llm_client

router = APIRouter()

_SYSTEM = """You are EV Pal's explanation assistant. Explain only the supplied
grounded context. Do not invent, estimate, or recompute specs, prices, policy
eligibility, TCO, SOH, rankings, or any other numeric values. If the context is
missing a needed value, say that it is not published or unavailable. Keep the
answer concise and state that it is an explanation, not a new calculation."""


@router.post("/explain", response_model=ChatExplainResponse)
def explain(req: ChatExplainRequest):
    prompt = (
        f"Tab: {req.tab}\n"
        f"User question: {req.question}\n"
        f"Grounded inputs and deterministic/retrieved results:\n{json.dumps(req.grounded_context, default=str)}"
    )
    explanation = get_llm_client().generate(
        prompt, _SYSTEM, purpose="copilot_explanation", tab=req.tab,
    )
    return ChatExplainResponse(explanation=str(explanation), model=settings.gemini_model)
