#!/usr/bin/env python3
"""Read-only quality-warning report for an unreviewed verification draft.

Flags review candidates; NOT scientific entailment validation or adjudication.
Never modifies evidence, draft, reviewer state, or produces a verdict.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re


def audit(draft):
    warnings = []
    criteria = draft.get("criteria") or []
    sources = draft.get("sources") or {}
    text = "\n".join(str(s.get("text", "")) for s in sources.values() if isinstance(s, dict)).lower()
    claim = (draft.get("claim") or {}).get("claim_text", "")

    def add(code, level, detail):
        warnings.append({"code": code, "severity": level, "detail": detail})

    if not criteria or not sources:
        add("MISSING_ASSESSMENT_DATA", "major", "Missing criteria or source texts")
    if draft.get("proposed_verdict") is not None:
        add("UNREVIEWED_VERDICT", "major", "Unreviewed draft must not carry a proposed final verdict")
    rev = draft.get("review") or {}
    if rev.get("decision") != "approve" or rev.get("method") == "model":
        add("INDEPENDENT_REVIEW_REQUIRED", "info", "Draft is not an independently approved scientific assessment")

    for criterion in criteria:
        cid = criterion.get("criterion_id", "?")
        rationale = str(criterion.get("rationale", "")).strip()
        if re.search(r"(?:-|\b(?:and|or|of|for|the|in|with|from|non))$", rationale, re.I):
            add("POSSIBLY_CLIPPED_RATIONALE", "major", f"{cid} ends abruptly: {rationale[-65:]!r}")
        if (criterion.get("applicability") == "direct"
                and re.search(r"\b(?:after waking|before bed|before meals|after meals)\b", criterion.get("wording", ""), re.I)
                and not re.search(r"\b(?:waking|upon waking|morning|bedtime|before bed|after meals|before meals)\b", text)):
            add("DIRECT_APPLICABILITY_NEEDS_CHECK", "review", f"{cid} claims direct applicability to event timing not found in source abstracts")

    outcome_terms = {
        "circulation": ("blood flow", "vascular function", "flow-mediated dilation", "circulatory outcome"),
        "blood pressure": ("blood pressure", "systolic", "diastolic"),
    }
    for gap in draft.get("evidence_gaps") or []:
        gap_lower = str(gap).lower()
        if not re.search(r"\b(?:no evidence|no studies|not studied|no data)\b", gap_lower):
            continue
        for topic, indicators in outcome_terms.items():
            if topic in gap_lower and any(indicator in text for indicator in indicators):
                add("POSSIBLE_OVERBROAD_EVIDENCE_GAP", "review",
                    f"Gap {gap!r} should distinguish direct claim support from source-reported {topic}-related measurements")

    if re.search(r"\(\s*\d+\s+words?\s*\)", str(draft.get("summary", "")), re.I):
        add("META_TEXT_IN_SUMMARY", "minor", "Summary contains a word-count artifact")

    has_event_claim = bool(re.search(r"\b(?:after waking|before bed|before meals|after meals)\b", claim, re.I))
    has_event_criterion = any(
        re.search(r"event timing|after waking|before bed|before meals|after meals", str(c.get("wording", "")), re.I)
        and c.get("role") == "qualifier"
        for c in criteria
    )
    if has_event_claim and not has_event_criterion:
        add("EVENT_TIMING_NOT_SEPARATE", "review", "Event-timing language is present in the claim but not assessed in a separate criterion")
    return {"claim_id": (draft.get("claim") or {}).get("claim_id"),
            "warning_count": len(warnings), "warnings": warnings,
            "scope": "Warning-only quality audit; no model calls, no entailment validation and no adjudicated verdict"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--draft", type=Path, required=True)
    args = p.parse_args()
    if not args.draft.is_file():
        p.error(f"Draft missing: {args.draft}")
    result = audit(json.loads(args.draft.read_text(encoding="utf-8")))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
