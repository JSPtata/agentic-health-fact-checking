"""Draft sources, unstated strength words and the resolved reference. No model or network."""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import prepare_assessment_draft as prep
import run_video

TEXT = ("Sleep is extremely underrated. Six to eight hours, you need to find a way to get that in, because "
        "it's also going to hamper with your productivity.")
CLAIM = {"claim_id": "c3", "claim_text": TEXT, "exposure": "get that in", "outcome": "hamper with your productivity",
         "context": "Six to eight hours",
         "reference": {"phrase": "get that in", "resolved_to": "Sleep", "quote": "Sleep is extremely underrated."}}
DRAFT = {"claim": {"claim_id": "c3", "claim_text": TEXT}, "summary": "Six to eight hours is optimal.",
         "criteria": [], "sources": {"PMID:39361395": {}}, "proposed_verdict": None}


def test_paused_claim_shows_draft_sources_without_verdict(tmp_path):
    spec = importlib.util.spec_from_file_location("site_server", ROOT / "clipevidence_site/serve.py")
    source = (ROOT / "clipevidence_site/serve.py").read_text().split('host = "0.0.0.0"')[0]
    server = importlib.util.module_from_spec(spec)
    exec(compile(source, spec.origin, "exec"), server.__dict__)
    folder = tmp_path / "claims" / hashlib.sha256(b"c3").hexdigest()[:16] / "verification"
    folder.mkdir(parents=True)
    (folder / "assessment-draft.json").write_text(json.dumps(DRAFT))
    report = {"status": "paused", "claims": [{"claim_id": "c3", "claim_text": TEXT,
              "status": "review_or_retry_required", "verdict": None}]}
    server.add_drafts(tmp_path, report)
    row = report["claims"][0]
    assert row["draft_sources"][0]["source_id"] == "PMID:39361395" and row["draft_warnings"] == ["optimal"]
    assert row["verdict"] is None and report["status"] == "paused"


def review(tmp_path, summary):
    seen = {}
    runner = object.__new__(run_video.Runner)
    runner.a = NS(review_mode="model", model="test")
    runner.ex = NS(source_text=lambda t: TEXT)
    runner.adj = NS(assessment_hash=lambda d: "0" * 64)
    runner.rv = NS(ReviewRecord=NS(model_validate=lambda r: None))
    runner.review_journal = lambda cid: NS(route=lambda h, v: v)

    def call(key, schema, prompt, validate):
        seen["prompt"] = prompt
        return validate({"decision": "accept", "extraction_faithful": True, "claim_requirements_complete": True,
                         "summary": "ok", "criterion_reviews": [], "resolved_objections": [],
                         "unresolved_objections": []})

    runner.call = call
    route, record, _ = runner.review(CLAIM, {}, {**DRAFT, "summary": summary}, "coverage", tmp_path)
    return seen["prompt"], record


def test_review_cannot_accept_unstated_strength_words(tmp_path):
    for word in ("optimal", "maximizes"):
        _, record = review(tmp_path / word, f"Sleep {word} productivity.")
        assert record["decision"] == "revise" and word in record["unresolved_objections"][0]["problem"]
    assert review(tmp_path / "plain", "Evidence is indirect.")[1]["decision"] == "accept"


def test_reference_reaches_verification_and_review(tmp_path):
    card = {"pmid": "1", "label": "partial", "status": "provisional_model_screen",
            "screening_assessment": {k: {"match": "partial"} for k in ("population", "intervention", "outcome", "context")},
            "source": {"pmid": "1", "text": "Short sleep was associated with lower productivity.",
                       "metadata": {"title": "Sample", "pmid": "1", "publication_types": []}}}
    prompt = prep.bounded_request(CLAIM, [card], 2)[0]
    for sent in (prompt, review(tmp_path, "Evidence is indirect.")[0]):
        assert 'refers to "Sleep"' in sent
    assert TEXT in prompt and "stated context/population: Six to eight hours" in prompt
    assert CLAIM["exposure"] == "get that in"
