"""Adapt live critical-review feedback to the v5 revision contract."""

from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1])
)

from scientific_revision_v5 import contracts
from verification_schemas import assessment_hash, sha
from review_feedback_router import route_review


def prepare_revision(
    draft,
    provenance,
    feedback,
    anchor_fn,
    decide
):

    parent_hash = assessment_hash(draft)
    claim_id = draft["claim"]["claim_id"]

    raw = feedback["raw_review"]
    record = feedback["review_record"]

    def check_unapproved(value):

        if (
            value["workflow_status"] != "incomplete"
            or value["review"]["decision"] != "revise"
            or value["review"]["claim_requirements_complete"] is not False
            or value.get("proposed_verdict") is not None
        ):
            raise ValueError("Only unapproved drafts may be revised")

        checked = decide(value, "0" * 64)

        if (
            checked["status"] != "blocked"
            or checked["verdict"] is not None
        ):
            raise ValueError("Unapproved draft passed adjudication")

    check_unapproved(draft)

    # Validate parent assessment and review identity.
    if (
        provenance.get("profile") != "claim-criteria-draft-v1"
        or provenance["claim_id"] != claim_id
        or provenance["assessment_sha256"] != parent_hash
        or feedback["claim_id"] != claim_id
        or feedback["draft_assessment_sha256"] != parent_hash
        or record["claim_id"] != claim_id
        or record["draft_assessment_sha256"] != parent_hash
    ):
        raise ValueError("Revision input binding mismatch")

    sources = draft["sources"]

    if not sources or {
        sid: item["text_sha256"]
        for sid, item in provenance["source_snapshots"].items()
    } != {
        sid: item["text_sha256"]
        for sid, item in sources.items()
    }:
        raise ValueError("Source snapshot mismatch")

    if route_review(raw).action != "revise":
        raise ValueError("Feedback does not authorize revision")

    if not raw["claim_requirements_complete"]:
        raise ValueError(
            "Missing claim requirements need separate correction"
        )

    expected_ids = {
        c["criterion_id"] for c in draft["criteria"]
    }

    reviewed_ids = [
        c["criterion_id"] for c in raw["criterion_reviews"]
    ]

    if (
        len(reviewed_ids) != len(expected_ids)
        or set(reviewed_ids) != expected_ids
    ):
        raise ValueError(
            "Critical review must cover each existing criterion"
        )

    # Reuse the existing v5 prompt and schema generator.
    prompt, schema, refs = contracts.build_request(
        draft,
        raw,
        anchor_fn,
        live_feedback=True
    )

    def validate(candidate):

        revised, ledger, plan, deltas = contracts.decode_revision(
            candidate,
            draft,
            refs
        )

        # Preserve the original evidence coverage limitation.
        revised["evidence_gaps"] = list(dict.fromkeys(
            revised["evidence_gaps"]
            + [provenance["coverage"]]
        ))

        # Carry previous scientific objections forward.
        objections = {}

        ranks = {
            "minor": 0,
            "major": 1,
            "critical": 2
        }

        for item in (
            draft["review"]["unresolved_objections"]
            + raw["unresolved_objections"]
            + revised["review"]["unresolved_objections"]
        ):
            problem = item["problem"]
            old = objections.get(problem)

            if (
                old is None
                or ranks[item["severity"]] > ranks[old["severity"]]
            ):
                objections[problem] = deepcopy(item)

        revised["review"]["unresolved_objections"] = list(
            objections.values()
        )

        revised["review"]["assessment_sha256"] = assessment_hash(
            revised
        )

        # Reject an unchanged assessment.
        if revised["review"]["assessment_sha256"] == parent_hash:
            raise ValueError("Revision did not change the assessment")

        risks = contracts.risk_flags(revised, ledger)

        if any(r["severity"] == "major" for r in risks):
            raise ValueError(
                "Revision failed existing scientific risk gate"
            )

        check_unapproved(revised)

        # Bind the revised draft to unchanged evidence.
        new_provenance = deepcopy(provenance)

        new_provenance["assessment_sha256"] = assessment_hash(
            revised
        )

        new_provenance["revision"] = {
            "parent_assessment_sha256": parent_hash,
            "parent_provenance_sha256": sha(
                json.dumps(
                    provenance,
                    sort_keys=True,
                    ensure_ascii=False
                ).encode()
            ),
            "review_request_sha256": feedback["request_sha256"],
            "independently_reviewed": False,
            "expert_validated": False,
        }

        return {
            "draft": revised,
            "provenance": new_provenance,
            "source_ledger": ledger,
            "targeted_plan": plan,
            "criterion_changes": deltas,
            "risk_flags": risks,
        }

    return prompt, schema, validate