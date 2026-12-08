"""
Multi-Agent Routing, Grounding Critic, Persistent Memory & Gemini Function-Calling
Orchestrator for EV Pal.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.database import get_session_factory
from app.db.models import AgentConversation, AgentMessage
from app.errors import LLMNotConfiguredError, LLMUnavailableError
from app.metrics import metrics
from app.observability import log_event, request_id_ctx
from app.services.agent_tools import TOOL_DEFINITIONS, execute_tool

_BASE_AGENT_PROMPT = """You are EV Pal's Agentic Decision Assistant for India's EV market.

Rules you MUST follow:
1. NEVER invent, guess, or manually calculate prices, TCO, subsidies, range, SOH, or charger locations.
2. ALWAYS call the provided tools (`search_ev_catalog`, `calculate_tco`, `estimate_range`, `estimate_battery_soh`, `check_policy_eligibility`, `search_policy_docs`, `search_owner_manuals`, `find_nearby_chargers`, `rank_recommendations`, `list_my_vehicles`, `list_my_vehicle_issues`, `dispatch_vehicle_issue`) to obtain real figures or act on the owner's vehicle/issues before answering.
3. For `dispatch_vehicle_issue`, keep `confirmed=false` unless the user explicitly confirmed sending, so the owner gets a Human-in-the-Loop confirmation preview first.
4. Clearly distinguish verified OEM vehicle data from illustrative/demo assumptions (policy rules, SOH synthetic ML model, TCO constants).
5. Keep the final answer well-structured, concise, and cite the exact numbers returned by the tools."""

_SPECIALIST_PROMPTS = {
    "diagnostics_service": "\n\nActive Specialist: Diagnostics & Service Agent. Focus on owner vehicle health, fault codes/manuals via `search_owner_manuals`, and safe HITL service-center dispatch.",
    "policy_charging": "\n\nActive Specialist: Policy & Charging Agent. Focus on state/central EV incentives, hybrid RAG policy citations, and live nearby public chargers.",
    "buyer_advisor": "\n\nActive Specialist: Buyer Advisor Agent. Focus on comparing 4W/2W EVs, TCO vs ICE savings, real-world range, and MCDM recommendations.",
}


def route_specialist(question: str, context: dict[str, Any] | None = None) -> str:
    q = (question or "").lower()
    if any(k in q for k in ("issue", "problem", "fault", "warning", "error", "service", "mail", "email", "whatsapp", "dispatch", "my vehicle", "my car", "my scooter", "soh", "health", "led")):
        return "diagnostics_service"
    if any(k in q for k in ("policy", "subsidy", "fame", "pm e-drive", "tax", "charger", "charging station", "near me", "ccs2")):
        return "policy_charging"
    if (context or {}).get("workspace_mode") == "owner" and "buy" not in q:
        return "diagnostics_service"
    return "buyer_advisor"


def verify_answer_grounding(answer: str, structured_results: dict[str, Any]) -> dict[str, Any]:
    """Deterministic Grounding Critic: cross-check large/decimal numeric figures in answer against tool outputs."""
    if not structured_results:
        return {
            "grounded": True,
            "verified_numbers_count": 0,
            "ungrounded_numbers": [],
            "note": "No tool numeric outputs required verification.",
        }
    tool_blob = json.dumps(structured_results, default=str)
    tool_nums = {
        n.replace(",", "").rstrip("0").rstrip(".") if "." in n else n.replace(",", "")
        for n in re.findall(r"\b\d[\d,]*(?:\.\d+)?\b", tool_blob)
    }

    answer_nums = re.findall(r"\b\d[\d,]*(?:\.\d+)?\b", answer or "")
    verified = 0
    ungrounded: list[str] = []
    for raw in answer_nums:
        norm = raw.replace(",", "")
        if "." in norm:
            norm = norm.rstrip("0").rstrip(".")
        # Ignore trivial small list ordinals/years (1..20, 2020..2030)
        try:
            val = float(norm)
        except ValueError:
            continue
        if val <= 20 or 2020 <= val <= 2030:
            continue
        if norm in tool_nums:
            verified += 1
        elif len(ungrounded) < 5:
            ungrounded.append(raw)

    return {
        "grounded": len(ungrounded) == 0,
        "verified_numbers_count": verified,
        "ungrounded_numbers": ungrounded,
        "note": (
            f"Verified {verified} numeric figure(s) against deterministic tool outputs."
            if not ungrounded
            else f"Detected {len(ungrounded)} figure(s) not directly matching raw tool JSON (check rounding/formatting)."
        ),
    }


def _build_gemini_tools(types_mod):
    decls = [
        types_mod.FunctionDeclaration(
            name=tool["name"],
            description=tool["description"],
            parameters=tool["parameters"],
        )
        for tool in TOOL_DEFINITIONS
    ]
    return [types_mod.Tool(function_declarations=decls)]


def _load_or_create_conversation(
    session: Session,
    *,
    user_id: int,
    conversation_id: str | None,
    title_hint: str,
    workspace_mode: str,
) -> tuple[AgentConversation, list[AgentMessage]]:
    conv: AgentConversation | None = None
    if conversation_id:
        conv = session.scalar(
            select(AgentConversation).where(
                AgentConversation.id == conversation_id,
                AgentConversation.user_id == user_id,
            )
        )
    if conv is None:
        conv = AgentConversation(
            id=str(uuid.uuid4()),
            user_id=user_id,
            title=title_hint.strip()[:120] or "EV Pal Chat",
            workspace_mode=workspace_mode or "buyer",
        )
        session.add(conv)
        session.flush()
        return conv, []

    history = session.scalars(
        select(AgentMessage)
        .where(AgentMessage.conversation_id == conv.id)
        .order_by(AgentMessage.id.asc())
        .limit(12)
    ).all()
    return conv, list(history)


def list_conversations(session: Session, *, user_id: int, limit: int = 20) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(AgentConversation)
        .where(AgentConversation.user_id == user_id)
        .order_by(AgentConversation.updated_at.desc(), AgentConversation.created_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": r.id,
            "title": r.title,
            "workspace_mode": r.workspace_mode,
            "created_at": r.created_at,
            "updated_at": r.updated_at,
        }
        for r in rows
    ]


def get_conversation_detail(session: Session, *, user_id: int, conversation_id: str) -> dict[str, Any] | None:
    conv = session.scalar(
        select(AgentConversation).where(
            AgentConversation.id == conversation_id,
            AgentConversation.user_id == user_id,
        )
    )
    if conv is None:
        return None
    msgs = session.scalars(
        select(AgentMessage).where(AgentMessage.conversation_id == conv.id).order_by(AgentMessage.id.asc())
    ).all()
    return {
        "id": conv.id,
        "title": conv.title,
        "workspace_mode": conv.workspace_mode,
        "created_at": conv.created_at,
        "updated_at": conv.updated_at,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "specialist": m.specialist,
                "tool_calls": m.tool_calls_json,
                "grounding_report": m.grounding_json,
                "created_at": m.created_at,
            }
            for m in msgs
        ],
    }


def delete_conversation(session: Session, *, user_id: int, conversation_id: str) -> bool:
    conv = session.scalar(
        select(AgentConversation).where(
            AgentConversation.id == conversation_id,
            AgentConversation.user_id == user_id,
        )
    )
    if conv is None:
        return False
    session.delete(conv)
    session.commit()
    return True


def run_agent_query(
    question: str,
    *,
    context: dict[str, Any] | None = None,
    max_steps: int = 5,
    user_id: int | None = None,
    require_auth_for_owner: bool = False,
    conversation_id: str | None = None,
) -> dict[str, Any]:
    if not settings.gemini_api_key:
        raise LLMNotConfiguredError()

    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise LLMUnavailableError() from exc

    specialist = route_specialist(question, context)
    system_instruction = _BASE_AGENT_PROMPT + _SPECIALIST_PROMPTS.get(specialist, "")

    conv_id_out: str | None = None
    history_msgs: list[AgentMessage] = []
    if user_id is not None:
        db = get_session_factory()()
        try:
            conv, history_msgs = _load_or_create_conversation(
                db,
                user_id=user_id,
                conversation_id=conversation_id,
                title_hint=question,
                workspace_mode=str((context or {}).get("workspace_mode", "buyer")),
            )
            conv_id_out = conv.id
            db.commit()
        finally:
            db.close()

    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(timeout=int(settings.llm_timeout_s * 1000)),
    )
    tools = _build_gemini_tools(types)

    contents: list[Any] = []
    for hm in history_msgs:
        role = "model" if hm.role == "assistant" else "user"
        contents.append(types.Content(role=role, parts=[types.Part.from_text(text=hm.content)]))

    user_text = question
    if context:
        user_text = f"{question}\n\nUser workspace context: {json.dumps(context, default=str)}"

    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_text)]))
    tool_traces: list[dict[str, Any]] = []
    structured_results: dict[str, Any] = {}

    started = time.perf_counter()
    status = "failed"
    model_used = settings.gemini_model
    final_answer = ""

    try:
        for _step in range(max_steps):
            response = client.models.generate_content(
                model=model_used,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    tools=tools,
                ),
            )
            fcalls = getattr(response, "function_calls", None) or []
            if not fcalls:
                final_answer = (response.text or "").strip()
                break

            if response.candidates and response.candidates[0].content:
                contents.append(response.candidates[0].content)

            response_parts = []
            for fc in fcalls:
                args = dict(fc.args or {})
                tool_out, trace = execute_tool(
                    fc.name,
                    args,
                    user_id=user_id,
                    require_auth_for_owner=require_auth_for_owner,
                )
                tool_traces.append(trace)
                structured_results.setdefault(fc.name, []).append(tool_out)
                response_parts.append(
                    types.Part.from_function_response(name=fc.name, response=tool_out)
                )
            contents.append(types.Content(role="user", parts=response_parts))

        if not final_answer:
            synth = client.models.generate_content(
                model=model_used,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction + "\nSummarize only the tool results already collected.",
                ),
            )
            final_answer = (synth.text or "Unable to synthesize a final response from tool outputs.").strip()

        grounding_report = verify_answer_grounding(final_answer, structured_results)
        status = "success"

        if conv_id_out is not None:
            db = get_session_factory()()
            try:
                db.add(AgentMessage(conversation_id=conv_id_out, role="user", content=question, specialist=specialist))
                db.add(
                    AgentMessage(
                        conversation_id=conv_id_out,
                        role="assistant",
                        content=final_answer,
                        specialist=specialist,
                        tool_calls_json=tool_traces,
                        grounding_json=grounding_report,
                    )
                )
                db.commit()
            finally:
                db.close()

        return {
            "answer": final_answer,
            "model": model_used,
            "specialist": specialist,
            "conversation_id": conv_id_out,
            "tool_calls": tool_traces,
            "structured_results": structured_results,
            "grounding_report": grounding_report,
        }
    except Exception as exc:
        raise LLMUnavailableError() from exc
    finally:
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        metrics.record_llm(status)
        log_event(
            "llm",
            "agent_orchestrator",
            provider="gemini",
            model=model_used,
            specialist=specialist,
            status=status,
            latency_ms=latency_ms,
            tool_count=len(tool_traces),
            request_id=request_id_ctx.get(),
        )
