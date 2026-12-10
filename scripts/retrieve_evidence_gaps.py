"""Run one bounded PubMed follow-up from an unapproved scientific revision."""
import argparse
import json
import os
from pathlib import Path
import re
from typing import Literal
from xml.etree.ElementTree import ParseError

from pydantic import Field
import requests

import diagnose_retrieval
import retrieval_controller
import verification_tools
from diagnose_retrieval import collect
from retrieval_controller import SharedRateNCBI, _generic_outcome, _term, compile_plan
from verification_schemas import ReadyReport, Strict, assessment_hash, sha
from verify_claim_agent import dump, exclusive_run


MAX_QUERIES = 2
RESULTS_PER_QUERY = 20


class Target(Strict):
    criterion_id: str = Field(min_length=1)
    gap_type: Literal[
        "timing", "endpoint", "population", "intervention", "comparator",
        "criterion_coverage", "conflicting_evidence", "study_design",
        "causality", "generality",
    ]
    context: str | None = None
    exposure_terms: list[str] = Field(default_factory=list, max_length=5)
    outcome_terms: list[str] = Field(default_factory=list, max_length=5)
    context_terms: list[str] = Field(default_factory=list, max_length=5)


class SearchSpec(Strict):
    exposure: str = Field(min_length=1)
    outcome: str = Field(min_length=1)
    targets: list[Target] = Field(min_length=1, max_length=MAX_QUERIES)


def query_key(query):
    return " ".join(query.casefold().split())


def prepare_round(revision_dir, claims_file, spec_file, prior_files):
    inputs = {}

    def read(label, path):
        raw = path.read_bytes()
        inputs[label] = {"path": str(path.resolve()), "sha256": sha(raw)}
        return json.loads(raw)

    draft = read("assessment", revision_dir / "assessment-draft.json")
    assessment = ReadyReport.model_validate(draft)
    plan = read("retrieval_plan", revision_dir / "retrieval-plan.json")
    audit = read("revision_audit", revision_dir / "revision-audit.json")
    claim_id = assessment.claim.claim_id
    digest = assessment_hash(draft)
    if (
        assessment.workflow_status != "incomplete"
        or assessment.review.decision != "revise"
        or assessment.proposed_verdict is not None
        or assessment.review.assessment_sha256 != digest
        or audit["schema_version"] != "scientific-revision-audit-v5"
        or audit["status"] != "candidate_requires_new_review"
        or audit["adjudication_allowed"] is not False
        or audit["revised_assessment_sha256"] != digest
        or audit["next_action"] != "targeted_retrieval"
        or plan["schema_version"] != "targeted-evidence-plan-v5"
        or plan["status"] != "proposed_not_executed"
        or plan["adjudication_allowed"] is not False
        or plan["next_action"] != "targeted_retrieval"
        or plan["source_coverage"] != len(assessment.sources)
        or plan["claim_id"] != claim_id
        or audit["claim_id"] != claim_id
    ):
        raise ValueError("Expected a matching unapproved revision requesting targeted retrieval")

    known_pmids = set()
    for source_id, source in draft["sources"].items():
        if sha(source["text"].encode()) != source["text_sha256"]:
            raise ValueError(f"Source text changed: {source_id}")
        pmid = re.fullmatch(r"PMID:([1-9][0-9]*)", source_id)
        if pmid:
            known_pmids.add(pmid[1])

    claims = read("claims", claims_file)["claims"]
    matching = [claim for claim in claims if claim["claim_id"] == claim_id]
    if len(matching) != 1 or matching[0]["claim_text"] != assessment.claim.claim_text:
        raise ValueError("Expected exactly one extracted claim with matching ID and wording")
    claim = matching[0]

    previous_queries = set()
    for i, path in enumerate(prior_files, 1):
        history = read(f"prior_evidence_{i}", path)
        previous = history["claims"]
        if len(previous) != 1 or any(previous[0][key] != claim[key] for key in ("claim_id", "claim_text")):
            raise ValueError(f"Prior evidence must belong to this claim: {path}")
        known_pmids.update(str(article["pmid"]) for article in previous[0]["evidence"])
        for search in history["searches"]:
            previous_queries.add(query_key(search["query"]))
            known_pmids.update(str(pmid) for pmid in search["returned_pmids"])

    spec = SearchSpec.model_validate(read("search_spec", spec_file))
    exposure = _term(spec.exposure)
    outcome = _term(spec.outcome)
    if _generic_outcome(outcome):
        raise ValueError("The outcome needs a specific measurable endpoint")
    criteria = {criterion.criterion_id: criterion for criterion in assessment.criteria}
    gaps = {}
    for gap in plan["targeted_gaps"]:
        if (
            gap["criterion_id"] not in criteria
            or gap["criterion_id"] in gaps
            or not isinstance(gap["gap"], str)
            or not gap["gap"].strip()
        ):
            raise ValueError("Invalid or duplicate criterion gap in the revision retrieval plan")
        gaps[gap["criterion_id"]] = gap["gap"]
    if len({target.criterion_id for target in spec.targets}) != len(spec.targets):
        raise ValueError("Select each criterion at most once per round")

    queries = {}
    for target in spec.targets:
        criterion = criteria.get(target.criterion_id)
        if criterion is None or target.criterion_id not in gaps:
            raise ValueError(f"No revision retrieval gap for criterion {target.criterion_id}")
        if target.gap_type in {"timing", "population", "comparator"}:
            if not target.context or target.context.casefold() not in criterion.wording.casefold():
                raise ValueError(f"Ground the {target.gap_type} search context in the criterion wording")

        # Search phrases come from the unchanged claim. Keep extractor fields
        # intact for downstream relevance and applicability screening.
        search_claim = {**claim, "exposure": exposure, "outcome": outcome, "context": target.context}
        terms = {
            name: sorted(getattr(target, name), key=str.casefold)
            for name in ("exposure_terms", "outcome_terms", "context_terms")
        }
        focused = compile_plan(search_claim, terms)[0]
        key = query_key(focused)
        if key in previous_queries:
            continue
        query = queries.setdefault(key, {"query": focused, "targets": []})
        query["targets"].append({
            "criterion_id": target.criterion_id,
            "criterion_wording": criterion.wording,
            "gap_type": target.gap_type,
            "gap": gaps[target.criterion_id],
        })

    return claim, {
        "profile": "targeted-evidence-retrieval-v6",
        "claim_id": claim_id,
        "inputs": inputs,
        "code": {
            Path(path).name: sha(Path(path).read_bytes())
            for path in (
                __file__, retrieval_controller.__file__, diagnose_retrieval.__file__,
                verification_tools.__file__,
            )
        },
        "excluded_pmids": sorted(known_pmids),
        "results_per_query": RESULTS_PER_QUERY,
        "queries": list(queries.values()),
    }


def execute_round(claim, binding, output, email):
    query_rows = binding["queries"]
    with exclusive_run(output):
        state_path = output / "state.json"
        evidence_path = output / "evidence-input.json"
        if state_path.exists():
            state = json.loads(state_path.read_bytes())
            if state["binding"] != binding:
                raise ValueError("Round inputs or code changed. Use a new output directory.")
            if "result" in state:
                if sha(evidence_path.read_bytes()) != state["result"]["evidence_sha256"]:
                    raise ValueError("Saved round evidence changed")
                return state["result"]
        else:
            if any(path.name != "run.lock" for path in output.iterdir()):
                raise ValueError("Expected an empty directory or an existing matching round")
            state = {"binding": binding, "cache": {}, "events": []}

        if query_rows and not email:
            raise ValueError("Set NCBI_EMAIL to your contact email for live retrieval")
        for event in state["events"]:
            if event["status"] == "started":
                event["status"] = "interrupted_unknown"
        state["status"] = "retrieving"
        dump(state_path, state)

        excluded = set(binding["excluded_pmids"])
        try:
            searches, _, returned, records = collect(
                SharedRateNCBI(output, state, email),
                [item["query"] for item in query_rows],
                results_per_query=binding["results_per_query"],
                exclude_pmids=excluded,
            )
        except (OSError, ValueError, ParseError, requests.RequestException):
            state["status"] = "retrieval_paused"
            dump(state_path, state)
            raise

        for search, item in zip(searches, query_rows, strict=True):
            search["targets"] = item["targets"]
        candidates = []
        for pmid in sorted(records, key=int):
            row = records[pmid].copy()
            abstract = row.pop("text")
            candidates.append({
                **row, "abstract": abstract, "abstract_sha256": sha(abstract.encode()),
                "abstract_available": bool(abstract.strip()),
            })

        if not query_rows:
            status = "stopped_no_new_queries"
        elif not returned - excluded:
            status = "stopped_no_new_pmids"
        elif not any(row["abstract_available"] for row in candidates):
            status = "stopped_no_usable_abstracts"
        else:
            status = "awaiting_relevance_screening"

        dump(evidence_path, {
            "claims": [{**claim, "evidence": candidates}],
            "searches": searches,
            "retrieval_scope": "New PubMed candidates awaiting screening. Prior evidence is linked in state.json.",
        })
        result = {
            "status": status,
            "evidence_sha256": sha(evidence_path.read_bytes()),
            "new_pmids": len(returned - excluded),
            "unresolved_pmids": sorted(returned - excluded - records.keys(), key=int),
            "adjudication_allowed": False,
        }
        state.update(status=status, result=result)
        dump(state_path, state)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision-dir", type=Path, required=True)
    parser.add_argument("--claims-file", type=Path, required=True)
    parser.add_argument("--search-spec", type=Path, required=True)
    parser.add_argument("--prior-evidence", type=Path, action="append", default=[],
                        help="Pass each previous evidence-input.json for this claim")
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--dry-run", action="store_true", help="Print the bound query plan without writing or searching")
    args = parser.parse_args()
    try:
        claim, binding = prepare_round(args.revision_dir, args.claims_file, args.search_spec, args.prior_evidence)
        if args.dry_run:
            print(json.dumps(binding, indent=2, ensure_ascii=False))
            return
        if args.out_dir is None:
            raise ValueError("Provide --out-dir for live retrieval")
        output = args.out_dir.resolve()
        protected = [args.revision_dir, args.claims_file, args.search_spec, *args.prior_evidence]
        if any(path.resolve().is_relative_to(output) for path in protected) or output.is_relative_to(args.revision_dir.resolve()):
            raise ValueError("Keep round output separate from the input artifacts")
        result = execute_round(claim, binding, output, os.environ.get("NCBI_EMAIL"))
        print(result["status"], output / "evidence-input.json")
    except requests.RequestException:
        parser.exit(2, "PubMed request failed. See the round state for checkpoint status.\n")
    except (OSError, ValueError, KeyError, TypeError, ParseError, RuntimeError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
