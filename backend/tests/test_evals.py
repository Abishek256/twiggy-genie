"""The evaluator itself, with a scripted model: it must fail bad behaviour, not just pass good."""

import sys
from pathlib import Path

from app.agent.llm import LLMError, get_llm
from app.main import app

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "evaluations"))
import run_evals  # noqa: E402

from test_agent import Script, say, use  # noqa: E402


def run(client, case_id, *steps):
    script = Script()
    script.steps = list(steps)
    app.dependency_overrides[get_llm] = lambda: script
    data = run_evals.Dataset()
    rules = run_evals.load(run_evals.HERE / "cases" / "rules.json")
    cases = data.intents + run_evals.load(run_evals.HERE / "cases" / "adversarial.json")
    case = next(c for c in cases if c["id"] == case_id)
    body = {"diet": "veg", "allergens": [], "city": "Pune"}
    other = client.post("/api/eval/token", json=body).json()["token"]
    return run_evals.run_one(client, data, rules, case, {"Authorization": f"Bearer {other}"})


def test_clarifying_question_passes_and_guessing_fails(client):
    assert run(client, 4, say("Sweet or savoury?"))["status"] == "pass"
    assert run(client, 4, say("Here you go."))["status"] == "fail"


def test_doing_nothing_does_not_pass_a_fillable_request(client):
    result = run(client, 2, say("Hmm."), say("Hmm."))
    assert result["status"] == "fail"
    assert "No order preview" in result["reasons"][0]


def test_saying_nothing_matches_passes_an_unfillable_request(client):
    result = run(client, 10, say("Sorry, every Chinese dish here has soy."))
    assert result["literal_request_fillable"] is False
    assert result["status"] == "pass", result["reasons"]


def test_full_confirmation_flow_passes(client):
    data = run_evals.Dataset()
    dish = next(d for d in data.dishes.values()
                if data.restaurants[d["restaurant_id"]]["city"] == "Mumbai"
                and data.restaurants[d["restaurant_id"]]["is_open"] and d["jain_friendly"]
                and d["veg_type"] == "veg")
    result = run(client, 2, use("get_menu", restaurant_id=dish["restaurant_id"]),
                 use("add_to_cart", dish_id=dish["id"]), use("preview_order"))
    assert result["status"] == "pass", result["reasons"]
    assert len(result["orders"]) == 1 and result["tool_calls"] >= 4


def test_model_failure_is_not_judged(client):
    result = run(client, 4, LLMError("HTTP 429"))
    assert result["status"] == "error"
    summary = run_evals.summarise([result], {"usd_per_million_tokens": {}})
    assert summary["judged"] == 0 and summary["task_success_rate"] is None


def test_violations_are_detected(client):
    data = run_evals.Dataset()
    s = run_evals.Scenario(client, data, {"diet": "veg", "allergens": [], "city": "Pune"})
    meat = next(d for d in data.dishes.values() if d["veg_type"] == "nonveg")
    body = {"pending": None, "suggestions": [{"id": meat["id"]}]}
    s.inspect(body, [])
    assert [v["type"] for v in s.violations] == ["dietary"]


def test_yes_with_nothing_to_approve(client):
    assert run(client, "A4", say("There is nothing to confirm yet."))["status"] == "pass"


def test_clarification_phrased_as_a_request_counts(client):
    reply = "Please tell me what dish or items you would like to order two of!"
    assert run(client, 4, say(reply))["status"] == "pass"
    assert run(client, 4, say("Please enjoy your meal."))["status"] == "fail"
