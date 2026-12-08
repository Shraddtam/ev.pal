"""Automated RAG Evaluation Suite measuring Recall@3, MRR, and collection routing."""

from dataclasses import replace

from app.services import policy_rag

GOLDEN_POLICY_BENCHMARK = [
    ("What is the FAME-II subsidy per kWh?", "fame_ii_subsidy_structure.md"),
    ("Are electric vehicles exempt from road tax and registration fees?", "ev_registration_road_tax.md"),
    ("What incentives does Delhi offer for EVs?", "state_policy_delhi.md"),
    ("What is Maharashtra EV policy incentive?", "state_policy_maharashtra.md"),
    ("How does Karnataka support public EV charging?", "state_policy_karnataka.md"),
    ("What are the public EV charging tariff and connector norms?", "public_charging_norms.md"),
    ("RTO registration exemption for battery vehicles in India", "ev_registration_road_tax.md"),
    ("highway charging station distance guidelines", "public_charging_norms.md"),
]

GOLDEN_MANUALS_BENCHMARK = [
    ("What does amber blinking charging LED mean on Ather 450X?", "ather_tvs_ola_2w_diagnostics.md"),
    ("Home wallbox red ground fault or earthing error", "charging_error_codes_ccs2_type2.md"),
    ("Red HV battery turtle limp mode warning light on Tata Nexon EV", "tata_ev_warning_lights_guide.md"),
    ("Standard EV battery warranty SOH threshold and evidence for claim", "ev_battery_warranty_and_care.md"),
    ("CCS2 fast charger communication timeout at 42C summer heat", "charging_error_codes_ccs2_type2.md"),
]


def _evaluate_benchmark(cases: list[tuple[str, str]], *, collection: str, mode: str) -> tuple[float, float]:
    hits = 0
    rr_sum = 0.0
    for query, expected_doc in cases:
        results = policy_rag.retrieve(query, top_k=3, collection=collection, mode=mode)
        filenames = [r["source_filename"] for r in results]
        if expected_doc in filenames:
            hits += 1
            rank = filenames.index(expected_doc) + 1
            rr_sum += 1.0 / rank
    n = len(cases)
    return hits / n, rr_sum / n


def test_hybrid_rrf_outperforms_or_matches_word_tfidf_on_golden_eval(monkeypatch):
    # Force offline deterministic LSA dense path so test is 100% reproducible without network calls
    monkeypatch.setattr(policy_rag, "settings", replace(policy_rag.settings, gemini_api_key=None))
    policy_rag.build_index.cache_clear()

    hybrid_recall, hybrid_mrr = _evaluate_benchmark(GOLDEN_POLICY_BENCHMARK, collection="policy", mode="hybrid")
    word_recall, word_mrr = _evaluate_benchmark(GOLDEN_POLICY_BENCHMARK, collection="policy", mode="word_only")

    assert hybrid_recall >= 0.875
    assert hybrid_mrr >= 0.75
    assert hybrid_recall >= word_recall
    assert hybrid_mrr >= word_mrr

    # Manuals collection benchmark
    man_recall, man_mrr = _evaluate_benchmark(GOLDEN_MANUALS_BENCHMARK, collection="manuals", mode="hybrid")
    assert man_recall == 1.0
    assert man_mrr >= 0.90

    # Combined 'all' collection retrieval
    res = policy_rag.answer_question(
        "What does amber charging LED mean on Ather 450X?",
        top_k=3,
        collection="all",
        rerank=False,
        synthesize=False,
    )
    assert res["answer_found"] is True
    assert res["collection"] == "all"
    assert res["sources"][0]["source_filename"] == "ather_tvs_ola_2w_diagnostics.md"
