"""Record abstract-level screening for a completed targeted PubMed round."""
import argparse
import json
from pathlib import Path
import re
from typing import Literal

from pydantic import Field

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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--notes", type=Path, help="Completed claim-criterion screening notes")
    parser.add_argument("--out-dir", type=Path)
    args = parser.parse_args()

    try:
        evidence_raw = args.evidence.read_bytes()
        round_data = load_round(evidence_raw)
        if args.notes is None:
            if args.out_dir:
                raise ValueError("Use --out-dir with completed --notes")
            print(json.dumps(review_packet(evidence_raw, round_data), indent=2, ensure_ascii=False))
            return

        if args.out_dir is None:
            raise ValueError("Provide --out-dir to save the screening report")
        output = args.out_dir.resolve()
        if any(path.resolve().is_relative_to(output) for path in (args.notes, args.evidence)):
            raise ValueError("Keep screening output separate from the input files")

        report = compile_report(evidence_raw, args.notes.read_bytes(), round_data)
        path = output / "targeted-screening.json"
        with exclusive_run(output):
            if path.exists():
                if json.loads(path.read_bytes()) != report:
                    raise ValueError("Existing screening report differs. Use a new output directory.")
            else:
                dump(path, report)
        print(report["status"], path)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
