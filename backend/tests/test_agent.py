"""Tests for the agent's decision part: metrics, the Gemini helper, decide_risk and build_run.

Offline tests use made-up tool results and a pretend Gemini (inside the tests only).
The live test asks the real Gemini once (needs GEMINI_API_KEY and GEMINI_MODEL in .env).
"""
import json

import pytest

from app import config
from app.agent import assessment, decision, gemini
from app.agent.decision import compact, decide_risk, trip_for_ai
from app.risk.metrics import _tool_data, summarize_risk_numbers
from app.tools.common import ToolError


def ok(data):          # a made-up successful tool result (TEST data)
    return {"ok": True, "source": "test", "fetched_at": "2026-12-12T09:00:00+03:00", "data": data}


def failed(error):
    return {"ok": False, "source": "test", "fetched_at": "2026-12-12T09:00:00+03:00", "error": error}


TRIP = {"goal": "TEST trip to Wadi Mujib", "destination": "Wadi Mujib", "departure": "2026-12-17T09:00:00+03:00",
        "group_size": 18, "group_type": "school", "leader_email": "leader@example.com",
        "backup_email": "backup@example.com", "leader_name": "Test Leader"}

TOOLS = {
    "rain_forecast": ok({"max_3h_mm": 12.8, "max_6h_mm": 15.0, "total_mm": 17.95, "hourly": []}),
    "rain_ensemble": ok({"members": 40, "threshold_3h_mm": 10.0, "share_above": 0.3,
                         "median_max_3h_mm": 6.1, "highest_max_3h_mm": 21.0}),
    "upstream_basin": ok({"area_km2": 4530.3, "outline": {"type": "Polygon", "coordinates": [[[35, 31]] * 500]}}),
    "waterways_near": ok({"points": [{"in_wadi": True}, {"in_wadi": False}]}),
    "official_warnings": ok({"warnings": [{"covers_points": True, "mentions_rain": True},
                                          {"covers_points": False, "mentions_flood": False}]}),
    "road_crossings:r1": ok({"crossings": [{}, {}]}),
    "road_crossings:r2": ok({"crossings": []}),
}


# --- metrics ---------------------------------------------------------------

def test_tool_data_returns_data_only_for_successful_tools():
    assert _tool_data({"x": ok({"a": 1})}, "x") == {"a": 1}
    assert _tool_data({"x": failed("down")}, "x") == {}
    assert _tool_data({}, "x") == {}


def test_numbers_are_collected_from_the_tools():
    n = summarize_risk_numbers(TOOLS)
    assert n["max_3h_mm"] == 12.8 and n["ensemble_share_above"] == 0.3 and n["basin_area_km2"] == 4530.3
    assert n["points_in_wadi"] == 1
    assert n["wadi_crossings_by_route"] == {"r1": 2, "r2": 0}
    assert n["official_warnings_in_window"] == 2 and n["official_warnings_covering_trip"] == 1
    assert n["official_warnings_about_rain_or_flood"] == 1


# --- what goes to the AI ------------------------------------------------------

def test_no_emails_or_names_go_to_the_ai():
    sent = json.dumps(trip_for_ai(TRIP))
    assert "@" not in sent and "Test Leader" not in sent and "Wadi Mujib" in sent


def test_map_shapes_are_not_sent():
    small = compact(TOOLS)
    assert "outline" not in small["upstream_basin"]["data"] and small["upstream_basin"]["data"]["area_km2"] == 4530.3


# --- the Gemini helper --------------------------------------------------------

@pytest.fixture
def fake_gemini_http(monkeypatch):
    state = {"answer": None, "calls": []}

    def fake_http_json(method, url, **kwargs):
        state["calls"].append((url, kwargs))
        if isinstance(state["answer"], Exception):
            raise state["answer"]
        return state["answer"]

    monkeypatch.setattr(gemini, "http_json", fake_http_json)
    monkeypatch.setattr(gemini.config, "get", lambda name, default="": {
        "GEMINI_API_KEY": "test-key", "GEMINI_MODEL": "test-model"}.get(name, default))
    return state


def test_ask_json_sends_the_right_request_and_reads_the_answer(fake_gemini_http):
    fake_gemini_http["answer"] = {"candidates": [{"finishReason": "STOP", "content": {"parts": [
        {"text": "thinking...", "thought": True}, {"text": '{"level": 2, "reasons": ["سبب"]}'}]}}]}
    assert gemini.ask_json("system", "user", {"type": "OBJECT"}) == {"level": 2, "reasons": ["سبب"]}
    url, call = fake_gemini_http["calls"][0]
    assert url.endswith("/models/test-model:generateContent")
    assert call["headers"]["x-goog-api-key"] == "test-key" and call["timeout"] == 60
    assert call["json"]["generationConfig"]["responseMimeType"] == "application/json"


@pytest.mark.parametrize("answer, message", [
    ({"promptFeedback": {"blockReason": "SAFETY"}}, "refused"),
    ({"candidates": []}, "no answer"),
    ({"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "{"}]}}]}, "cut off"),
    ({"candidates": [{"content": {"parts": [{"text": "not json"}]}}]}, "JSON"),
    (ToolError("HTTP 429"), "request failed"),
])
def test_ask_json_problems_become_ai_errors(fake_gemini_http, answer, message):
    fake_gemini_http["answer"] = answer
    with pytest.raises(gemini.AIError, match=message):
        gemini.ask_json("system", "user", {"type": "OBJECT"})


# --- decide_risk ---------------------------------------------------------------

@pytest.fixture
def fake_ai(monkeypatch):
    state = {"answer": None, "sent": None}

    def fake_ask_json(system, user, schema, max_tokens=4096):
        state["sent"] = json.loads(user)
        if isinstance(state["answer"], Exception):
            raise state["answer"]
        return state["answer"]

    monkeypatch.setattr(decision, "ask_json", fake_ask_json)
    return state


def test_ai_level_and_reasons_come_back_with_tool_numbers(fake_ai):
    fake_ai["answer"] = {"level": 2, "reasons": ["أمطار متوقعة فوق الحوض"], "numbers": {"max_3h_mm": 999}}
    r = decide_risk(TRIP, TOOLS)
    assert r["level"] == 2 and r["reasons"] == ["أمطار متوقعة فوق الحوض"]
    assert r["numbers"]["max_3h_mm"] == 12.8                     # the AI cannot change the numbers
    assert "@" not in json.dumps(fake_ai["sent"])                # no emails were sent


@pytest.mark.parametrize("answer", [gemini.AIError("Gemini request failed: HTTP 503"),
                                    {"level": 7, "reasons": ["x"]}, {"level": "2", "reasons": ["x"]},
                                    {"level": 1, "reasons": []}])
def test_any_ai_problem_gives_level_zero(fake_ai, answer):
    fake_ai["answer"] = answer
    r = decide_risk(TRIP, TOOLS)
    assert r["level"] == 0 and r["reasons"] and "problem" in r


def test_missing_critical_tool_forces_level_zero_even_if_the_ai_disagrees(fake_ai):
    tools = dict(TOOLS, rain_forecast=failed("timeout after 10 s"))
    fake_ai["answer"] = {"level": 1, "reasons": ["خطر منخفض"]}
    r = decide_risk(TRIP, tools)
    assert r["level"] == 0 and "rain_forecast" in r["reasons"][0]
    assert fake_ai["sent"]["critical_gaps"] == ["rain_forecast: timeout after 10 s"]


def test_the_prompt_forbids_calling_anything_safe():
    assert "Never describe a place, route or level as safe" in decision.SYSTEM_PROMPT


# --- build_run -----------------------------------------------------------------

def test_missing_trip_fields_give_level_zero_without_asking_the_ai(monkeypatch):
    monkeypatch.setattr(assessment, "decide_risk", lambda *a: pytest.fail("the AI must not be asked"))
    run = assessment.build_run({"goal": "TEST"}, {})
    assert run["risk"]["level"] == 0 and "departure" in run["risk"]["reasons"][0]


def test_options_and_messages_are_arabic_and_never_say_safe(monkeypatch):
    for level in (0, 1, 2, 3):
        monkeypatch.setattr(assessment, "decide_risk", lambda *a, lv=level: {"level": lv, "reasons": ["r"], "numbers": {}})
        run = assessment.build_run(TRIP, TOOLS)
        text = json.dumps(run["proposal"], ensure_ascii=False)
        assert "آمن" not in text and "safe" not in text.lower()
        assert all(o["label"] and o["why"] for o in run["proposal"]["options"])
        assert all(o["label_en"] and o["why_en"] for o in run["proposal"]["options"])   # the English page
        assert run["proposal"]["message_en"]


def test_english_reasons_come_back_next_to_the_arabic(fake_ai):
    fake_ai["answer"] = {"level": 2, "reasons": ["أمطار متوقعة فوق الحوض"], "reasons_en": ["Rain is expected over the basin"]}
    r = decide_risk(TRIP, TOOLS)
    assert r["reasons_en"] == ["Rain is expected over the basin"]


@pytest.mark.parametrize("english", [None, [], ["  "], "not a list"])
def test_a_missing_english_copy_does_not_change_the_assessment(fake_ai, english):
    fake_ai["answer"] = {"level": 2, "reasons": ["سبب"]} | ({} if english is None else {"reasons_en": english})
    r = decide_risk(TRIP, TOOLS)
    assert r["level"] == 2 and "problem" not in r and r["reasons_en"] == ["سبب"]     # the Arabic is shown instead


def test_level_zero_reasons_have_an_english_copy_too(fake_ai):
    fake_ai["answer"] = gemini.AIError("Gemini request failed: HTTP 503")
    r = decide_risk(TRIP, TOOLS)
    assert r["level"] == 0 and r["reasons_en"] and "AI" in r["reasons_en"][0]


# --- live ------------------------------------------------------------------------

@pytest.mark.live
@pytest.mark.skipif(not (config.get("GEMINI_API_KEY") and config.get("GEMINI_MODEL")),
                    reason="GEMINI_API_KEY or GEMINI_MODEL is empty in .env")
def test_real_gemini_assesses_made_up_evidence():
    r = decide_risk(TRIP, TOOLS)          # TEST evidence, real AI
    print(f"\nlevel {r['level']}: {r['reasons']} {r.get('problem', '')}")
    assert "problem" not in r, r
    assert r["level"] in (0, 1, 2, 3) and all(isinstance(x, str) for x in r["reasons"])
