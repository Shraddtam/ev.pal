"""
Hybrid, heading-aware Policy & OEM Manuals RAG service.

Features:
1. Multi-collection support: `policy` (central/state EV rules), `manuals`
   (OEM diagnostics, charging error codes, warranty & care), or `all`.
2. Heading-aware Markdown chunking (retaining document title + section heading).
3. 3-way Hybrid Reciprocal Rank Fusion (RRF):
   - Word (1,2)-gram TF-IDF lexical similarity
   - Character (3,5)-gram `char_wb` TF-IDF fuzzy/acronym similarity
   - Dense semantic vector similarity (Google `gemini-embedding-001` when
     configured and reachable, with local TruncatedSVD LSA dense fallback).
4. Optional LLM Re-Ranking (`rerank=True`) of top-10 RRF candidates down to top-k.
5. Optional grounded LLM synthesis via Gemini over the retrieved chunks only,
   falling back cleanly to verbatim passage return when disabled or unavailable.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PureWindowsPath
from typing import Literal

import numpy as np
import yaml
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.preprocessing import normalize

from app.config import MANUALS_CORPUS_DIR, POLICY_CORPUS_DIR, settings
from app.db.database import database_is_reachable, get_session_factory
from app.db.repositories import PolicyRepository


@dataclass
class Chunk:
    doc_title: str
    doc_filename: str
    last_verified: str
    disclaimer: str
    text: str
    collection: str = "policy"
    section: str | None = None
    indexed_text: str = ""

    def __post_init__(self):
        if not self.indexed_text:
            prefix = f"{self.doc_title} {self.section or ''}".strip()
            self.indexed_text = f"{prefix}\n{self.text}".strip()


def _parse_markdown_with_frontmatter(path: Path) -> tuple[dict, str]:
    raw = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.DOTALL)
    if not match:
        return {}, raw
    frontmatter_text, body = match.groups()
    meta = yaml.safe_load(frontmatter_text) or {}
    return meta, body


def _chunk_body_with_sections(body: str) -> list[tuple[str | None, str]]:
    """Split Markdown into paragraph chunks while tracking the nearest heading."""
    current_section: str | None = None
    chunks: list[tuple[str | None, str]] = []
    for block in body.split("\n\n"):
        part = block.strip()
        if not part:
            continue
        lines = part.splitlines()
        if lines[0].lstrip().startswith("#"):
            heading = lines[0].lstrip("#").strip()
            current_section = heading
            remainder = "\n".join(lines[1:]).strip()
            if len(remainder) > 40:
                chunks.append((current_section, remainder))
            continue
        if len(part) > 40:
            chunks.append((current_section, part))
    return chunks


def _chunk_body(body: str) -> list[str]:
    return [text for _sec, text in _chunk_body_with_sections(body)]


def _load_dir_chunks(directory: Path, collection: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    if not directory.is_dir():
        return chunks
    for path in sorted(directory.glob("*.md")):
        meta, body = _parse_markdown_with_frontmatter(path)
        for section, text in _chunk_body_with_sections(body):
            chunks.append(
                Chunk(
                    doc_title=meta.get("title", path.stem),
                    doc_filename=path.name,
                    last_verified=str(meta.get("last_verified", "unknown")),
                    disclaimer=meta.get("disclaimer", "").strip(),
                    text=text,
                    collection=collection,
                    section=section,
                )
            )
    return chunks


def _load_corpus(collection: Literal["policy", "manuals", "all"] = "policy") -> list[Chunk]:
    chunks: list[Chunk] = []

    if collection in ("policy", "all"):
        loaded_from_db = False
        if database_is_reachable():
            try:
                session = get_session_factory()()
                try:
                    records = PolicyRepository(session).chunks()
                    if records:
                        for record in records:
                            chunks.append(
                                Chunk(
                                    doc_title=record["source_document"],
                                    doc_filename=PureWindowsPath(record["source_filename"]).name,
                                    last_verified=record["last_verified"],
                                    disclaimer=record["disclaimer"],
                                    text=record["text"],
                                    collection="policy",
                                    section=record.get("section"),
                                )
                            )
                        loaded_from_db = True
                finally:
                    session.close()
            except Exception:
                pass
        if not loaded_from_db:
            chunks.extend(_load_dir_chunks(POLICY_CORPUS_DIR, "policy"))

    if collection in ("manuals", "all"):
        chunks.extend(_load_dir_chunks(MANUALS_CORPUS_DIR, "manuals"))

    return chunks


def _embed_with_gemini(texts: list[str]) -> np.ndarray | None:
    """Compute normalized dense embeddings with Gemini `gemini-embedding-001` if configured."""
    if not settings.gemini_api_key or not texts:
        return None
    try:
        from google import genai

        client = genai.Client(api_key=settings.gemini_api_key)
        vectors: list[list[float]] = []
        # Batch in chunks of 32 to stay well within API payload limits
        for start in range(0, len(texts), 32):
            batch = texts[start : start + 32]
            res = client.models.embed_content(model="gemini-embedding-001", contents=batch)
            embeddings = getattr(res, "embeddings", None) or []
            if len(embeddings) != len(batch):
                return None
            for item in embeddings:
                vectors.append(list(item.values))
        arr = np.asarray(vectors, dtype=np.float32)
        return normalize(arr)
    except Exception:
        return None


@lru_cache(maxsize=4)
def build_index(collection: Literal["policy", "manuals", "all"] = "policy"):
    """Build word-ngram + char-ngram TF-IDF matrices plus LSA/Gemini dense vectors."""
    chunks = _load_corpus(collection)
    corpus_texts = [c.indexed_text for c in chunks]
    word_vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
    char_vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5))
    word_matrix = word_vec.fit_transform(corpus_texts) if corpus_texts else None
    char_matrix = char_vec.fit_transform(corpus_texts) if corpus_texts else None

    # Local dense LSA semantic space (always available offline)
    svd = None
    lsa_matrix = None
    if word_matrix is not None and word_matrix.shape[0] >= 3 and word_matrix.shape[1] >= 4:
        n_comp = min(48, word_matrix.shape[0] - 1, word_matrix.shape[1] - 1)
        if n_comp >= 2:
            svd = TruncatedSVD(n_components=n_comp, random_state=42)
            lsa_matrix = normalize(svd.fit_transform(word_matrix))

    return {
        "collection": collection,
        "chunks": chunks,
        "word_vectorizer": word_vec,
        "char_vectorizer": char_vec,
        "word_matrix": word_matrix,
        "char_matrix": char_matrix,
        "svd": svd,
        "lsa_matrix": lsa_matrix,
        "gemini_matrix": None,  # Lazily populated on first live query if API key is active
    }


def _semantic_scores(index: dict, query: str) -> tuple[np.ndarray, str]:
    """Return dense semantic cosine scores and mode label ('gemini_dense' or 'lsa_dense')."""
    chunks: list[Chunk] = index["chunks"]
    if not chunks:
        return np.zeros(0), "none"

    if settings.gemini_api_key:
        if index.get("gemini_matrix") is None:
            index["gemini_matrix"] = _embed_with_gemini([c.indexed_text for c in chunks])
        gem_mat = index.get("gemini_matrix")
        if gem_mat is not None:
            q_vec = _embed_with_gemini([query])
            if q_vec is not None and q_vec.shape[0] == 1:
                return cosine_similarity(q_vec, gem_mat)[0], "hybrid_rrf_gemini_dense"

    svd = index.get("svd")
    lsa_mat = index.get("lsa_matrix")
    if svd is not None and lsa_mat is not None:
        q_lsa = normalize(svd.transform(index["word_vectorizer"].transform([query])))
        return cosine_similarity(q_lsa, lsa_mat)[0], "hybrid_rrf_lsa_dense"

    return np.zeros(len(chunks)), "hybrid_rrf_lexical"


def _llm_rerank(query: str, candidates: list[dict], top_k: int) -> tuple[list[dict], bool]:
    """Re-rank top-N RRF candidates using Gemini down to top_k."""
    if not settings.gemini_api_key or len(candidates) <= 1:
        return candidates[:top_k], False
    try:
        from app.services.llm_client import get_llm_client

        numbered = [
            {"idx": i, "title": c["source_document"], "section": c.get("section"), "text": c["text"][:500]}
            for i, c in enumerate(candidates)
        ]
        prompt = (
            f"Query: {query}\n\nCandidates:\n{json.dumps(numbered, ensure_ascii=False)}\n\n"
            f"Return ONLY a JSON array of the best {min(top_k, len(candidates))} candidate indices "
            "ordered from most relevant to least relevant, e.g. [2, 0, 1]."
        )
        system = "You are a strict document relevance reranker. Output only a valid JSON array of integer indices."
        raw = get_llm_client().generate(prompt, system, purpose="rag_rerank", tab="policy")
        match = re.search(r"\[[0-9,\s]+\]", str(raw))
        if not match:
            return candidates[:top_k], False
        indices = [int(i) for i in json.loads(match.group(0)) if isinstance(i, int) and 0 <= i < len(candidates)]
        if not indices:
            return candidates[:top_k], False
        seen = set()
        ordered: list[dict] = []
        for idx in indices:
            if idx not in seen:
                seen.add(idx)
                ordered.append(candidates[idx])
        for i, cand in enumerate(candidates):
            if len(ordered) >= top_k:
                break
            if i not in seen:
                ordered.append(cand)
        return ordered[:top_k], True
    except Exception:
        return candidates[:top_k], False


def retrieve(
    query: str,
    top_k: int = 3,
    *,
    state_filter: str | None = None,
    collection: Literal["policy", "manuals", "all"] = "policy",
    mode: Literal["hybrid", "word_only"] = "hybrid",
) -> list[dict]:
    index = build_index(collection)
    chunks: list[Chunk] = index["chunks"]
    if not chunks:
        return []

    word_scores = cosine_similarity(index["word_vectorizer"].transform([query]), index["word_matrix"])[0]
    if mode == "word_only":
        scored = [(float(word_scores[i]), i) for i in range(len(chunks)) if word_scores[i] > 0.0]
        scored.sort(key=lambda x: -x[0])
        return [
            {
                "text": chunks[idx].text,
                "section": chunks[idx].section,
                "collection": chunks[idx].collection,
                "source_document": chunks[idx].doc_title,
                "source_filename": chunks[idx].doc_filename,
                "last_verified": chunks[idx].last_verified,
                "disclaimer": chunks[idx].disclaimer,
                "relevance_score": round(float(score), 4),
            }
            for score, idx in scored[:top_k]
        ]

    char_scores = cosine_similarity(index["char_vectorizer"].transform([query]), index["char_matrix"])[0]
    sem_scores, _sem_mode = _semantic_scores(index, query)

    word_ranks = {int(idx): rank + 1 for rank, idx in enumerate(np.argsort(word_scores)[::-1])}
    char_ranks = {int(idx): rank + 1 for rank, idx in enumerate(np.argsort(char_scores)[::-1])}
    sem_ranks = {int(idx): rank + 1 for rank, idx in enumerate(np.argsort(sem_scores)[::-1])}

    k_rrf = 30.0
    state_term = state_filter.strip().lower() if state_filter and state_filter.lower() != "all" else None

    scored_hybrid: list[tuple[float, int]] = []
    for idx, chunk in enumerate(chunks):
        w = float(word_scores[idx])
        c = float(char_scores[idx])
        s = float(sem_scores[idx]) if len(sem_scores) == len(chunks) else 0.0
        if w <= 0.0 and c < 0.08 and s < 0.15:
            continue
        rrf = (
            (1.0 / (k_rrf + word_ranks[idx]))
            + 0.5 * (1.0 / (k_rrf + char_ranks[idx]))
            + 0.75 * (1.0 / (k_rrf + sem_ranks[idx]))
        )
        combined = min(1.0, 0.50 * w + 0.20 * c + 0.25 * max(0.0, s) + 2.5 * rrf)
        if state_term:
            haystack = f"{chunk.doc_title} {chunk.doc_filename} {chunk.text}".lower()
            if state_term in haystack:
                combined = min(1.0, combined + 0.12)
        scored_hybrid.append((combined, idx))

    scored_hybrid.sort(key=lambda item: -item[0])
    results = []
    for score, idx in scored_hybrid[:top_k]:
        chunk = chunks[idx]
        results.append(
            {
                "text": chunk.text,
                "section": chunk.section,
                "collection": chunk.collection,
                "source_document": chunk.doc_title,
                "source_filename": chunk.doc_filename,
                "last_verified": chunk.last_verified,
                "disclaimer": chunk.disclaimer,
                "relevance_score": round(float(score), 4),
            }
        )
    return results


def answer_question(
    query: str,
    top_k: int = 3,
    *,
    state_filter: str | None = None,
    collection: Literal["policy", "manuals", "all"] = "policy",
    rerank: bool = False,
    synthesize: bool = False,
) -> dict:
    """Retrieve relevant policy/manual passages with optional re-ranking and cited synthesis."""
    fetch_k = max(top_k, 10) if rerank else top_k
    results = retrieve(query, top_k=fetch_k, state_filter=state_filter, collection=collection)
    index = build_index(collection)
    retrieval_mode = "hybrid_rrf_gemini_dense" if index.get("gemini_matrix") is not None else "hybrid_rrf_lsa_dense"

    if not results:
        return {
            "query": query,
            "answer_found": False,
            "collection": collection,
            "retrieval_mode": retrieval_mode,
            "reranked": False,
            "synthesized": False,
            "answer": (
                "No relevant information was found in the selected corpus for this question. "
                "Try rephrasing or switching between Policy and Manuals."
            ),
            "sources": [],
        }

    reranked = False
    if rerank and len(results) > top_k:
        results, reranked = _llm_rerank(query, results, top_k)
    else:
        results = results[:top_k]

    answer_text = results[0]["text"]
    synthesized = False
    if synthesize:
        try:
            from app.services.llm_client import get_llm_client

            numbered = [
                f"[{i + 1}] {r['source_document']} (verified {r['last_verified']}): {r['text']}"
                for i, r in enumerate(results)
            ]
            prompt = (
                f"Question: {query}\n\n"
                f"Retrieved passages:\n{json.dumps(numbered, ensure_ascii=False)}"
            )
            system = (
                "You are EV Pal's grounded assistant. Answer ONLY using the supplied retrieved "
                "passages. Cite passages inline as [1], [2], etc. Never invent subsidy amounts, "
                "dates, or technical procedures not present in the passages."
            )
            summary = get_llm_client().generate(prompt, system, purpose="policy_rag_synthesis", tab="policy")
            if summary and str(summary).strip():
                answer_text = str(summary).strip()
                synthesized = True
        except Exception:
            synthesized = False

    return {
        "query": query,
        "answer_found": True,
        "collection": collection,
        "retrieval_mode": retrieval_mode,
        "reranked": reranked,
        "synthesized": synthesized,
        "answer": answer_text,
        "sources": results,
    }
