"""Pure routing policy for validated critical-review feedback."""
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Route:
    action: Literal["accept", "revise", "retrieve", "pause"]
    reason: str


def route_review(
    review: dict,
    *,
    revisions_used: int = 0,
    retrieval_rounds_used: int = 0,
    max_revisions: int = 2,
    max_retrieval_rounds: int = 2,
) -> Route:

    # Validate retry budgets.
    for name, value in (
        ("revisions_used", revisions_used),
        ("retrieval_rounds_used", retrieval_rounds_used),
        ("max_revisions", max_revisions),
        ("max_retrieval_rounds", max_retrieval_rounds),
    ):
        if type(value) is not int or value < 0:
            raise ValueError(f"{name} must be a non-negative integer")

    # Validate routing inputs.
    if not isinstance(review, dict):
        raise ValueError("Review must be a dictionary")

    decision = review.get("decision")
    if decision not in ("accept", "revise", "needs_more_evidence"):
        raise ValueError("Unknown review decision")

    for flag in ("extraction_faithful", "claim_requirements_complete"):
        if type(review.get(flag)) is not bool:
            raise ValueError(f"{flag} must be a boolean")

    objections = review.get("unresolved_objections")

    if not isinstance(objections, list):
        raise ValueError("unresolved_objections must be a list")

    for item in objections:
        if (
            not isinstance(item, dict)
            or item.get("severity") not in ("critical", "major", "minor")
            or not isinstance(item.get("problem"), str)
            or not item["problem"].strip()
        ):
            raise ValueError("Invalid unresolved objection")

    # A wrong claim must not trigger additional evidence retrieval.
    if not review["extraction_faithful"]:
        return Route("pause", "claim_extraction_unfaithful")

    # Fix incomplete claim criteria before targeted retrieval.
    if not review["claim_requirements_complete"]:
        reason = "incomplete_claim_requirements"

    elif decision == "needs_more_evidence":
        if retrieval_rounds_used >= max_retrieval_rounds:
            return Route("pause", "retrieval_budget_exhausted")

        return Route("retrieve", "additional_evidence_requested")

    elif decision == "revise":
        reason = "revision_requested"

    elif any(
        o["severity"] in ("major", "critical")
        for o in objections
    ):
        reason = "blocking_review_objections"

    else:
        # Eligible for final validation, not automatically approved.
        return Route("accept", "review_eligible_for_validation")

    if revisions_used >= max_revisions:
        return Route("pause", "revision_budget_exhausted")

    return Route("revise", reason)