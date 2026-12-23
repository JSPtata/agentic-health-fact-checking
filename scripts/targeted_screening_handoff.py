"""Bind a saved targeted screen and earlier assessment for the claim graph."""
import json
from pathlib import Path

from prepare_assessment_draft import build
from screen_evidence_gaps import compile_report, load_round
from verification_schemas import ReadyReport, assessment_hash, sha


def load_handoff(manifest_path):
    manifest_path = Path(manifest_path).resolve()
    refs = {}

    def read(name, path):
        raw = path.read_bytes()
        refs[name] = {"path": str(path), "sha256": sha(raw)}
        return raw

    manifest = json.loads(read("manifest", manifest_path))
    fields = ("evidence", "notes", "screening", "assessment")
    if (
        not isinstance(manifest, dict)
        or set(manifest) != set(fields)
        or not all(isinstance(manifest[name], str) and manifest[name].strip() for name in fields)
    ):
        raise ValueError("Targeted handoff must name the evidence, notes, screening and assessment files")

    raw = {name: read(name, (manifest_path.parent / manifest[name]).resolve()) for name in fields}
    round_data = load_round(raw["evidence"])
    claim, articles, _, _, _ = round_data
    report = compile_report(raw["evidence"], raw["notes"], round_data)
    if json.loads(raw["screening"]) != report:
        raise ValueError("Screening report does not match the evidence and notes")

    draft = json.loads(raw["assessment"])
    prior = ReadyReport.model_validate(draft)
    if (
        prior.claim.claim_id != claim["claim_id"]
        or prior.claim.claim_text != claim["claim_text"]
        or prior.workflow_status != "incomplete"
        or prior.proposed_verdict is not None
        or prior.review.decision != "revise"
        or prior.review.claim_requirements_complete
        or prior.review.assessment_sha256 != assessment_hash(draft)
    ):
        raise ValueError("Targeted screening requires the unchanged, unapproved assessment for this claim")
    criteria = {item.criterion_id: item.wording for item in prior.criteria}
    if len(criteria) != len(prior.criteria) or any(
        criteria.get(row["criterion_id"]) != row["criterion_wording"]
        for row in report["criteria"]
    ):
        raise ValueError("Targeted screening criteria differ from the prior assessment")

    earlier = {}
    for source_id, source in draft["sources"].items():
        prefix, _, pmid = source_id.partition(":")
        abstract = source["text"]
        if prefix != "PMID" or not pmid.isascii() or not pmid.isdigit() or pmid.startswith("0"):
            raise ValueError(f"Expected a prior PubMed abstract: {source_id}")
        if sha(abstract.encode()) != source["text_sha256"]:
            raise ValueError(f"Prior abstract was modified: {source_id}")
        earlier[pmid] = {
            "pmid": pmid, "abstract": abstract, "abstract_sha256": source["text_sha256"],
        }
    if not earlier or earlier.keys() & articles.keys():
        raise ValueError("Expected prior evidence and a distinct set of follow-up candidates")

    candidates = {
        row["criterion_id"]: row["reverification_candidate_pmids"]
        for row in report["criteria"] if row["reverification_candidate_pmids"]
    }
    result = {
        "inputs": refs,
        "candidate_pmids_by_criterion": candidates,
        "unresolved_criteria": [row["criterion_id"] for row in report["criteria"]],
        "criterion_actions": {row["criterion_id"]: row["next_action"] for row in report["criteria"]},
        "adjudication_allowed": False,
    }
    bundle = None
    if candidates:
        new_pmids = sorted(set().union(*candidates.values()), key=int)
        bundle = {
            "schema_version": "targeted-appraisal-bundle-v1",
            "claim": claim,
            "claim_requirements": [
                {"criterion_id": item.criterion_id, "wording": item.wording, "role": item.role}
                for item in prior.criteria
            ],
            "articles": {**earlier, **{pmid: articles[pmid] for pmid in new_pmids}},
            **result,
        }
    return claim, result, bundle


def draft_from_notes(bundle_ref, notes_ref):
    raw = {}
    for name, ref in (("bundle", bundle_ref), ("notes", notes_ref)):
        raw[name] = Path(ref["path"]).read_bytes()
        if sha(raw[name]) != ref["sha256"]:
            raise ValueError(f"Saved appraisal {name} changed")

    bundle = json.loads(raw["bundle"])
    notes = json.loads(raw["notes"])
    if notes.get("bundle_sha256") != bundle_ref["sha256"]:
        raise ValueError("Appraisal notes must name the exact bundle hash")
    requirements = [
        {key: item[key] for key in ("criterion_id", "wording", "role")}
        for item in notes["criteria"]
    ]
    if requirements != bundle["claim_requirements"]:
        raise ValueError("Appraisal must preserve the original claim criteria and wording")

    return build(bundle, notes)
