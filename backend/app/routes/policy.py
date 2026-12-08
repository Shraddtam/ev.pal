import re
from pathlib import PureWindowsPath

from fastapi import APIRouter, HTTPException

from app.config import MANUALS_CORPUS_DIR, POLICY_CORPUS_DIR
from app.models.policy import (
    PolicyAnswerResponse,
    PolicyEligibilityRequest,
    PolicyEligibilityResponse,
    PolicyQuestionRequest,
)
from app.services import ev_catalog, policy_eligibility, policy_rag
from app.services.ev_documents import OFFICIAL_POLICY_RESOURCES

router = APIRouter()
_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9_.-]+\.md$")


@router.post("/ask", response_model=PolicyAnswerResponse)
def ask(req: PolicyQuestionRequest):
    return policy_rag.answer_question(
        req.question,
        top_k=req.top_k,
        state_filter=req.state_filter,
        collection=req.collection,
        rerank=req.rerank,
        synthesize=req.synthesize,
    )


@router.get("/documents")
def list_policy_documents():
    """Return all local policy & OEM manual corpus documents plus official government portals."""
    docs = []
    for collection, directory in (("policy", POLICY_CORPUS_DIR), ("manuals", MANUALS_CORPUS_DIR)):
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.md")):
            meta, _body = policy_rag._parse_markdown_with_frontmatter(path)
            docs.append(
                {
                    "filename": path.name,
                    "collection": collection,
                    "title": meta.get("title", path.stem),
                    "last_verified": str(meta.get("last_verified", "unknown")),
                    "disclaimer": str(meta.get("disclaimer", "")).strip(),
                }
            )
    return {"documents": docs, "official_portals": OFFICIAL_POLICY_RESOURCES}


@router.get("/documents/{filename}")
def get_policy_document(filename: str):
    """Return full text of a local policy or manual corpus Markdown file."""
    filename = PureWindowsPath(filename).name
    if not _SAFE_FILENAME_RE.fullmatch(filename):
        raise HTTPException(status_code=400, detail="Invalid policy document filename")
    path = POLICY_CORPUS_DIR / filename
    if not path.is_file():
        path = MANUALS_CORPUS_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"Policy document '{filename}' not found")
    meta, body = policy_rag._parse_markdown_with_frontmatter(path)
    return {
        "filename": path.name,
        "title": meta.get("title", path.stem),
        "last_verified": str(meta.get("last_verified", "unknown")),
        "disclaimer": str(meta.get("disclaimer", "")).strip(),
        "content": body.strip(),
    }


@router.post("/eligibility", response_model=PolicyEligibilityResponse)
def check_eligibility(req: PolicyEligibilityRequest):
    body_type = req.body_type
    vehicle_type = req.vehicle_type
    price_inr = req.ex_showroom_price_inr
    battery_kwh = req.battery_kwh

    if req.model_id:
        model = ev_catalog.get_ev_model(req.model_id)
        if model is None:
            raise HTTPException(status_code=404, detail=f"EV model '{req.model_id}' not found")
        body_type = model.body_type
        vehicle_type = model.vehicle_type
        if model.price_inr is not None:
            price_inr = model.price_inr
        if model.battery_kwh is not None:
            battery_kwh = model.battery_kwh

    return policy_eligibility.check_eligibility(
        state=req.state,
        vehicle_type=vehicle_type,
        body_type=body_type,
        buyer_category=req.buyer_category,
        ex_showroom_price_inr=price_inr,
        battery_kwh=battery_kwh,
        has_old_vehicle_to_scrap=req.has_old_vehicle_to_scrap,
    )
