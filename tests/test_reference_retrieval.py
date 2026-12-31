"""The fitness-01 sleep claim. Stand-ins replace the model and PubMed."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import claim_reference as ref
import gemini_backend
import retrieval_controller as rc

CLAIM_TEXT = ("Six to eight hours, you need to find a way to get that in, because it's also going to "
              "hamper with your productivity.")
CLAIM = {"claim_id": "fitness-01-c003", "claim_text": CLAIM_TEXT, "exposure": "get that in",
         "outcome": "hamper with your productivity", "context": "Six to eight hours"}


def test_reference_resolves_without_changing_the_claim():
    found = ref.resolve(CLAIM, "Sleep is extremely underrated. " + CLAIM_TEXT)
    assert found["resolved_to"] == "Sleep" and found["quote"] == "Sleep is extremely underrated."
    assert CLAIM["exposure"] == "get that in"


def test_unclear_reference_is_not_guessed():
    for earlier in ("", "That statement is important. ", "Some people say a lot. "):
        assert ref.resolve(CLAIM, earlier + CLAIM_TEXT) is None
    assert not ref.referential("this diet")


def test_repeated_zero_result_plan_falls_back_to_new_query(tmp_path, monkeypatch):
    claim = {**CLAIM, "reference": ref.resolve(CLAIM, "Sleep is extremely underrated. " + CLAIM_TEXT)}
    plan = {"exposure_terms": ["sleep hours"], "outcome_terms": ["efficiency"], "context_terms": []}
    reply = NS(raise_for_status=lambda: None, json=lambda: {
        "done": True, "done_reason": "stop", "message": {"content": json.dumps(plan)}})
    monkeypatch.setattr(gemini_backend, "planner_post", lambda *a, **k: reply)
    monkeypatch.setattr(rc, "SharedRateNCBI", lambda *a: None)
    sent = []

    def nothing(api, queries, **kwargs):
        sent.append(list(queries))
        return [{"query": q, "total_matches": 0, "returned_pmids": []} for q in queries], set(), set(), {}

    monkeypatch.setattr(rc, "collect", nothing)
    result = rc.retrieve(claim, tmp_path, "test-model", "student@example.com")
    retry = sent[1][0]
    assert '"sleep"[tiab]' in retry and '"productivity"[tiab]' in retry
    assert "eight" not in retry and "get that in" not in " ".join(sent[0] + sent[1])
    assert result["status"] == "retrieval_no_usable_abstracts"
    assert "repeated the terms" in result["reason"]
    assert rc.retrieve(claim, tmp_path, "test-model", "student@example.com") == result and len(sent) == 2
