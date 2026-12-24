"""Record abstract-level screening for a completed targeted PubMed round."""
import argparse
import json
import os
from pathlib import Path
import re
from typing import Literal

from pydantic import Field

import local_quote_backend
import screen_relevance_batch
from local_quote_backend import quote_anchors
from screen_relevance_batch import Screen, label, validate
from verification_schemas import Strict, sha
from verify_claim_agent import dump, exclusive_run


class ScreeningDecision(Strict):
    criterion_id: str = Field(min_length=1)
    pmid: str = Field(pattern=r"^[1-9][0-9]*$")
    assessment: Screen


class ReviewNotes(Strict):
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reviewer: str = Field(min_length=1)
    method: Literal["human", "assisted", "model"]
    decisions: list[ScreeningDecision]


def load_round(raw):
    evidence = json.loads(raw)
    rows = evidence["claims"]
    if len(rows) != 1:
        raise ValueError("Expected exactly one claim in targeted retrieval evidence")
    claim = {key: value for key, value in rows[0].items() if key != "evidence"}
    if not all(isinstance(claim[key], str) and claim[key].strip() for key in ("claim_id", "claim_text")):
        raise ValueError("Missing claim identity")

    articles = {}
    anchors = {}
    for article in rows[0]["evidence"]:
        pmid, abstract = article["pmid"], article["abstract"]
        if not re.fullmatch(r"[1-9][0-9]*", pmid) or pmid in articles:
            raise ValueError(f"Invalid or duplicate PMID: {pmid}")
        if (
            article["kind"] != "pubmed_abstract"
            or sha(abstract.encode()) != article["abstract_sha256"]
            or bool(abstract.strip()) != article["abstract_available"]
        ):
            raise ValueError(f"Invalid PubMed abstract or hash: {pmid}")
        articles[pmid] = article
        anchors[pmid] = quote_anchors(abstract) if abstract.strip() else {}

    targets = {}
    returned = {}
    for search in evidence["searches"]:
        for target in search["targets"]:
            criterion_id = target["criterion_id"]
            if targets.setdefault(criterion_id, target) != target:
                raise ValueError(f"Inconsistent retrieval target: {criterion_id}")
            returned.setdefault(criterion_id, set()).update(search["returned_pmids"])

    if not targets:
        raise ValueError("No executed criterion-specific searches to screen")
    unassigned = articles.keys() - set().union(*returned.values())
    if unassigned:
        raise ValueError(f"Candidates have no targeted search: {', '.join(sorted(unassigned))}")

    return claim, articles, anchors, targets, returned


def review_packet(raw, round_data):
    claim, articles, anchors, targets, returned = round_data
    return {
        "claim": claim,
        "targets": list(targets.values()),
        "abstracts": [
            {
                "pmid": pmid,
                "title": article["title"],
                "criterion_ids": [cid for cid in targets if pmid in returned[cid]],
                "quote_anchors": anchors[pmid],
            }
            for pmid, article in articles.items()
        ],
        "notes_template": {
            "evidence_sha256": sha(raw),
            "reviewer": "",
            "method": "assisted",
            "decisions": [],
        },
    }


def compile_report(evidence_raw, notes_raw, round_data):
    claim, articles, anchors, targets, returned = round_data
    notes = ReviewNotes.model_validate_json(notes_raw)
    if notes.evidence_sha256 != sha(evidence_raw):
        raise ValueError("Screening notes do not match the exact retrieval evidence file")

    expected = {
        (cid, pmid)
        for cid in targets for pmid in returned[cid] & articles.keys()
        if articles[pmid]["abstract_available"]
    }
    decisions = {}
    for row in notes.decisions:
        key = (row.criterion_id, row.pmid)
        if key not in expected or key in decisions:
            raise ValueError(f"Unexpected or duplicate screening decision for {key}")
        decisions[key] = row.assessment.model_dump()
    if missing := expected - decisions.keys():
        pairs = ", ".join(f"{cid}/{pmid}" for cid, pmid in sorted(missing))
        raise ValueError(f"Missing screening decisions: {pairs}")

    criteria = []
    for cid, target in targets.items():
        screens = []
        outside_snapshot = sorted(returned[cid] - articles.keys(), key=int)
        for pmid in sorted(returned[cid] & articles.keys(), key=int):
            article = articles[pmid]
            item = {
                "pmid": pmid,
                "title": article["title"],
                "abstract_sha256": article["abstract_sha256"],
            }
            if not article["abstract_available"]:
                screens.append({**item, "label": "abstract_unavailable"})
                continue

            assessment = validate(decisions[cid, pmid], anchors[pmid], claim)
            if (
                target["gap_type"] in {"timing", "population", "comparator"}
                and assessment["context"]["match"] == "not_applicable"
            ):
                raise ValueError(f"Screening must evaluate the {target['gap_type']} gap: {cid}/{pmid}")
            screens.append({
                **item,
                "label": label(assessment, claim),
                "assessment": assessment,
                "quotations": {
                    qid: anchors[pmid][qid]
                    for axis in ("exposure", "outcome", "context")
                    for qid in assessment[axis]["quote_ids"]
                },
            })

        candidates = [item["pmid"] for item in screens if item["label"] == "candidate_match"]
        if candidates:
            next_action = "appraise_candidates_alongside_prior_evidence"
        elif not screens or any(item["label"] in {"unclear", "abstract_unavailable"} for item in screens):
            next_action = "review_source_availability_or_scope"
        else:
            next_action = "keep_criterion_unresolved_and_review_search_coverage"
        criteria.append({
            **target,
            "screens": screens,
            "returned_pmids_outside_candidate_snapshot": outside_snapshot,
            "reverification_candidate_pmids": candidates,
            "next_action": next_action,
        })

    has_candidates = any(row["reverification_candidate_pmids"] for row in criteria)
    return {
        "schema_version": "targeted-evidence-screening-v1",
        "claim": claim,
        "evidence_sha256": sha(evidence_raw),
        "notes_sha256": sha(notes_raw),
        "reviewer": notes.reviewer,
        "method": notes.method,
        "status": "reverification_candidates_available" if has_candidates else "no_reverification_candidates",
        "criteria": criteria,
        "adjudication_allowed": False,
    }


def save_report(output, report):
    path = output / "targeted-screening.json"
    if path.exists():
        if json.loads(path.read_bytes()) != report:
            raise ValueError("Existing screening report differs. Use a new output directory.")
    else:
        dump(path, report)
    return path


def screen_automatically(evidence_raw, round_data, output, model, budget):
    claim, articles, _, targets, returned = round_data
    jobs = []
    for cid, target in targets.items():
        screen_claim = claim
        if target["gap_type"] in {"timing", "population", "comparator"} and not claim.get("context"):
            screen_claim = {**claim, "context": target["criterion_wording"]}
        for pmid in sorted(returned[cid] & articles.keys(), key=int):
            article = articles[pmid]
            if article["abstract_available"]:
                jobs.append((cid, pmid, {
                    "key": f"{cid}/{pmid}", "claim": screen_claim, "source_id": f"PMID:{pmid}",
                    "target": target, "source": {"text": article["abstract"], "metadata": article},
                }))

    binding = {
        "profile": "targeted-model-screening-v1", "evidence_sha256": sha(evidence_raw),
        "model": model, "code": {Path(p).name: sha(Path(p).read_bytes()) for p in
                                 (__file__, screen_relevance_batch.__file__, local_quote_backend.__file__)},
    }
    with exclusive_run(output):
        state_file = output / "state.json"
        if state_file.exists():
            state = json.loads(state_file.read_bytes())
            if state["binding"] != binding:
                raise ValueError("Screening evidence, code or model changed; use a new output directory")
        else:
            if any(path.name != "run.lock" for path in output.iterdir()):
                raise ValueError("Automatic screening needs a fresh output directory")
            state = {"binding": binding, "outputs": {}, "events": []}
        if budget > 0 and any(job["key"] not in state["outputs"] for _, _, job in jobs):
            model_digest = screen_relevance_batch.model_digest(model)
            if state.get("model_digest", model_digest) != model_digest:
                raise ValueError("Installed screening model changed; use a new output directory")
            state["model_digest"] = model_digest
        for event in state["events"]:
            if event["status"] == "started":
                event["status"] = "interrupted_unknown"
        dump(state_file, state)

        remaining = [budget]
        decisions = []
        for cid, pmid, job in jobs:
            if remaining[0] <= 0 and job["key"] not in state["outputs"]:
                return "screening_budget_pending", state_file
            value = screen_relevance_batch.call(output, state, job, model, remaining)
            if value is None:
                return "screening_budget_pending", state_file
            decisions.append({"criterion_id": cid, "pmid": pmid, "assessment": value})

        notes = {"evidence_sha256": sha(evidence_raw), "reviewer": model, "method": "model",
                 "decisions": decisions}
        notes_path = output / "screening-notes.json"
        if not notes_path.exists():
            dump(notes_path, notes)
        notes_raw = notes_path.read_bytes()
        if json.loads(notes_raw) != notes:
            raise ValueError("Saved model screening notes differ from the checkpoint")
        report = compile_report(evidence_raw, notes_raw, round_data)
        return report["status"], save_report(output, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--notes", type=Path, help="Completed claim-criterion screening notes")
    modes.add_argument("--auto", action="store_true", help="Screen criterion/abstract pairs with local Ollama")
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--model", default="qwen3:4b")
    parser.add_argument("--max-new-calls", type=int, choices=range(0, 21), default=6)
    args = parser.parse_args()

    try:
        evidence_raw = args.evidence.read_bytes()
        round_data = load_round(evidence_raw)
        if args.notes is None and not args.auto:
            if args.out_dir:
                raise ValueError("Use --out-dir with --auto or completed --notes")
            print(json.dumps(review_packet(evidence_raw, round_data), indent=2, ensure_ascii=False))
            return

        if args.out_dir is None:
            raise ValueError("Provide --out-dir to save the screening report")
        output = args.out_dir.resolve()
        if any(path and path.resolve().is_relative_to(output) for path in (args.notes, args.evidence)):
            raise ValueError("Keep screening output separate from the input files")

        if args.auto:
            os.environ["HEALTH_MODEL_BACKEND"] = "ollama"
            status, path = screen_automatically(evidence_raw, round_data, output, args.model, args.max_new_calls)
            print(status, path)
            return 2 if status == "screening_budget_pending" else 0

        report = compile_report(evidence_raw, args.notes.read_bytes(), round_data)
        with exclusive_run(output):
            path = save_report(output, report)
        print(report["status"], path)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
