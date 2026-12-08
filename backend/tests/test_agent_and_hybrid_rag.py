from types import SimpleNamespace

from app.routes import agent as agent_route
from app.services import agent_orchestrator, agent_tools, llm_client, policy_rag


def test_hybrid_rag_state_filter_and_synthesis(monkeypatch):
    policy_rag.build_index.cache_clear()
    results = policy_rag.retrieve("EV purchase subsidy road tax", top_k=3, state_filter="Delhi")
    assert len(results) > 0
    assert any("delhi" in r["source_filename"].lower() or "delhi" in r["source_document"].lower() for r in results)

    class FakeLLM:
        def generate(self, prompt, system, **_kwargs):
            return "Delhi EV policy provides illustrative incentives [1]."

    monkeypatch.setattr(llm_client, "get_llm_client", lambda: FakeLLM())
    ans = policy_rag.answer_question("Delhi EV subsidy", top_k=3, state_filter="Delhi", synthesize=True)
    assert ans["answer_found"] is True
    assert ans["synthesized"] is True
    assert "[1]" in ans["answer"]


def test_agent_tools_execute_deterministically():
    res_cat, tr_cat = agent_tools.execute_tool("search_ev_catalog", {"vehicle_type": "two_wheeler"})
    assert tr_cat["ok"] is True
    assert res_cat["count"] >= 5

    res_tco, tr_tco = agent_tools.execute_tool(
        "calculate_tco",
        {"model_id": "tata-nexon-ev", "state": "Maharashtra", "annual_km": 12000},
    )
    assert tr_tco["ok"] is True
    assert res_tco["total_cost_of_ownership_inr"] > 0

    res_rng, tr_rng = agent_tools.execute_tool("estimate_range", {"model_id": "tata-nexon-ev", "driving_mix": "highway"})
    assert tr_rng["ok"] is True
    assert res_rng["full_charge_real_world_km"] > 0

    res_soh, tr_soh = agent_tools.execute_tool(
        "estimate_battery_soh",
        {"age_months": 36, "mileage_km": 50000, "fast_charge_pct": 25, "climate_zone": "hot"},
    )
    assert tr_soh["ok"] is True
    assert 0 <= res_soh["estimated_soh_pct"] <= 100


def test_agent_orchestrator_multi_step_function_calling(monkeypatch):
    tools_resp = agent_route.list_agent_tools()
    assert len(tools_resp["tools"]) == 12

    turn = {"n": 0}

    class FakeModels:
        def generate_content(self, **_kwargs):
            turn["n"] += 1
            if turn["n"] == 1:
                fc = SimpleNamespace(name="calculate_tco", args={"model_id": "tata-tiago-ev", "state": "Delhi", "annual_km": 10000})
                content = SimpleNamespace(role="model", parts=[])
                return SimpleNamespace(
                    function_calls=[fc],
                    candidates=[SimpleNamespace(content=content)],
                    text="",
                )
            return SimpleNamespace(
                function_calls=[],
                candidates=[],
                text="Computed 5-year TCO for Tata Tiago.ev in Delhi using deterministic tool output.",
            )

    class FakeClient:
        def __init__(self, **_kwargs):
            self.models = FakeModels()

    from dataclasses import replace
    import google.genai as genai

    monkeypatch.setattr(genai, "Client", FakeClient)
    monkeypatch.setattr(agent_orchestrator, "settings", replace(agent_orchestrator.settings, gemini_api_key="test-key"))

    out = agent_orchestrator.run_agent_query("What is the 5-year TCO for Tata Tiago.ev in Delhi?")
    assert len(out["tool_calls"]) == 1
    assert out["tool_calls"][0]["tool"] == "calculate_tco"
    assert out["tool_calls"][0]["ok"] is True
    assert out["specialist"] == "buyer_advisor"
    assert out["grounding_report"]["grounded"] is True
    assert "Tiago.ev" in out["answer"]

    from app.services import fault_diagnosis
    diag = fault_diagnosis.diagnose_vehicle_image(user_note="Red HV turtle limp mode light on dashboard")
    assert diag["diagnosis"]["severity"] == "critical"
    assert diag["diagnosis"]["safe_to_drive"] is False
    assert len(diag["manual_references"]) > 0
