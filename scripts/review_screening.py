"""Automatic, quote-grounded screening for targeted retrieval rounds."""
import json

from local_quote_backend import compact_schema
from screen_relevance_batch import PROMPT, Screen, validate
from screen_evidence_gaps import load_round, compile_report
from verification_schemas import sha

CONTEXT_GAPS = {"timing", "population", "comparator"}
MAX_SCREEN_PAIRS = 40


def encode(value):
    return json.dumps(
        value,
        indent=2,
        ensure_ascii=False
    ).encode("utf-8")


def screening_request(claim, target, article, anchors):

    require_context = (
        bool(claim.get("context"))
        or target["gap_type"] in CONTEXT_GAPS
    )

    schema = compact_schema(Screen.model_json_schema())

    for axis in ("Axis", "ContextAxis"):
        schema["$defs"][axis]["properties"]["quote_ids"]["items"] = {
            "type": "string",
            "enum": list(anchors)
        }

    if require_context:
        schema["$defs"]["ContextAxis"]["properties"]["match"]["enum"].remove(
            "not_applicable"
        )

    prompt = PROMPT + """
Evaluate the specified criterion and gap as well as the unchanged claim.
Do not treat the reviewer's objection as a proven finding.
A timing, population or comparator gap must be assessed under context,
even if the extracted context is empty.
If applicability is uncertain, mark it unclear or partial.
A matching article is only a candidate for appraisal, not proof.
INPUT:
""" + json.dumps({
        "claim": {
            k: claim.get(k) for k in (
                "claim_id", "claim_text",
                "exposure", "outcome", "context"
            )
        },
        "target": target,
        "pmid": article["pmid"],
        "title": article["title"],
        "publication_types": article.get("publication_types", []),
        "complete_abstract": anchors,
    }, ensure_ascii=False, sort_keys=True)

    def check(value):

        checked = validate(value, anchors, claim)

        if (
            require_context
            and checked["context"]["match"] == "not_applicable"
        ):
            raise ValueError(
                "Targeted screening requires context assessment"
            )

        return checked

    return prompt, schema, check


def screen_round(claim, retrieval, evidence_raw, reviewer, call):

    if (
        retrieval.get("status") != "awaiting_relevance_screening"
        or retrieval.get("adjudication_allowed") is not False
        or retrieval.get("evidence_sha256") != sha(evidence_raw)
    ):
        raise ValueError(
            "Expected matching targeted evidence awaiting screening"
        )

    round_data = load_round(evidence_raw)

    actual_claim, articles, anchors, targets, returned = round_data

    if actual_claim != claim:
        raise ValueError("Targeted screening claim changed")

    pairs = sorted(
        (cid, pmid)
        for cid in targets
        for pmid in returned[cid] & articles.keys()
        if articles[pmid]["abstract_available"]
    )

    if (
        not pairs
        or len(targets) > 2
        or len(pairs) > MAX_SCREEN_PAIRS
    ):
        raise ValueError("Invalid targeted screening scope")

    notes = {
        "evidence_sha256": sha(evidence_raw),
        "reviewer": reviewer,
        "method": "model",
        "decisions": [],
    }

    for cid, pmid in pairs:

        prompt, schema, check = screening_request(
            claim,
            targets[cid],
            articles[pmid],
            anchors[pmid]
        )

        key = (
            f"targeted-screen/{claim['claim_id']}/"
            f"{notes['evidence_sha256']}/{cid}/{pmid}"
        )

        value = check(
            call(key, schema, prompt, check)
        )

        notes["decisions"].append({
            "criterion_id": cid,
            "pmid": pmid,
            "assessment": value,
        })

    report = compile_report(
        evidence_raw,
        encode(notes),
        round_data
    )

    return notes, report
