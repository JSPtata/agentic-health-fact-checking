"""Reserve a screening slot for an abstract reporting the claimed outcome."""
import argparse
import json
import re


_BODY_FAT_OUTCOME = re.compile(
    r"\b(?:body[- ]fat|fat mass|(?:lose|lost|losing|loss of) (?:a lot of )?fat|fat loss)\b(?![- ]free)",
    re.IGNORECASE,
)
MAGNITUDE_PATTERN = r"\b(?:a lot|large amounts?|substantial(?:ly)?|dramatic(?:ally)?)\b"
_HEADING = re.compile(
    r"\b(background|objectives?|aims?|purpose|(?:materials and )?methods|design|"
    r"(?:main )?outcome measures|results|findings|limitations?|conclusions?)\s*:",
    re.IGNORECASE,
)
_FAT_MEASURE = re.compile(
    r"\b(?:body[- ]fat|fat mass)\b(?![- ]free)",
    re.IGNORECASE,
)
_MEASUREMENT = re.compile(
    r"\b(?:measur\w*|assess\w*|quantif\w*|chang\w*|reduc\w*|"
    r"decreas\w*|increas\w*|loss|lost|gain\w*|differ\w*|fell|rose|DXA|DEXA)\b",
    re.IGNORECASE,
)
_REGIONAL_FAT = re.compile(
    r"\b(?:abdominal|visceral|subcutaneous|trunk|hepatic|liver|"
    r"intrahepatic|regional)\s+(?:body[- ]fat|fat mass|fat loss)\b",
    re.IGNORECASE,
)
_NOT_MEASURED = re.compile(
    r"\b(?:reasons? for|motivations? for|goals? (?:of|was|were)|wanted to|aimed to"
    r"|(?:body[- ]fat|fat mass)\s+(?:was |were |is )?not\s+(?:measured|assessed|reported)"
    r"|did not (?:measure|assess|report)\s+(?:body[- ]fat|fat mass))\b",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"(?<!\bvs\.)(?<=[.!?])\s+|\n\s*\n", re.IGNORECASE)

# Require a local link between the fat endpoint and the number. A weight
# estimate elsewhere in the sentence, a p-value or a CI level cannot qualify.
_AMOUNT = re.compile(
    r"""
    \b(?:body[-\s]fat(?:\s+percentage)?|fat\s+mass)\b\s*
    (?:
        (?:was\s+|were\s+|has\s+)?(?:decreased|increased|reduced|changed|fell|rose)
        \s+(?:by\s+)?
      | \(\s*(?:
            (?:mean\s+)?(?:difference\s+in\s+)?change[,:]\s*
          | (?=[+−–-])                               # Signed change
          | (?=\d+(?:\.\d+)?\s*(?:kg|g|%)\s+to\s+\d)  # Start and end
        )
    )
    [+−–-]?\s*\d+(?:\.\d+)?\s*
    (?:k?g\b(?!\s*/)|%(?!\s*(?:CI\b|confidence\b)))
    """,
    re.IGNORECASE | re.VERBOSE,
)
# Abstracts can report two measurements instead of a difference. Keep the
# original quote so screening can identify the comparison and its units.
_VALUE = r"[+−–-]?\s*\d+(?:\.\d+)?"
_VALUE_WITH_SPREAD = rf"{_VALUE}(?:\s*±\s*{_VALUE})?"
_PAIRED_AMOUNT = re.compile(
    rf"\b(?:fat\s+mass|body[-\s]fat(?:\s+percentage)?)\b"
    rf"(?:\s*\(\s*from\s+{_VALUE_WITH_SPREAD}\s*(?:kg|g|%)\s+to\s+"
    rf"{_VALUE_WITH_SPREAD}\s*(?:k?g\b(?!\s*/)|%)"
    rf"|\s*%\s*=\s*{_VALUE_WITH_SPREAD}\s+(?:vs\.?|to)\s+{_VALUE_WITH_SPREAD})",
    re.IGNORECASE,
)


def body_fat_outcome(claim):
    outcome = claim.get("outcome") or ""
    return bool(_BODY_FAT_OUTCOME.search(outcome) and not _REGIONAL_FAT.search(outcome))


def reported_body_fat(abstract, *, results_only=False, prefer_amount=False):
    """Find a measured or reported fat-mass cue within a structured abstract."""
    sections = {"results", "findings"}
    if not results_only:
        sections.update({"methods", "materials and methods", "outcome measures", "main outcome measures"})
    first = None
    headings = list(_HEADING.finditer(abstract))
    for i, heading in enumerate(headings):
        section = heading[1].casefold()
        if section not in sections:
            continue
        end = headings[i + 1].start() if i + 1 < len(headings) else len(abstract)
        for sentence in _SENTENCE.split(abstract[heading.end():end].strip()):
            # A regional fat measure alone is a different outcome.
            remaining = _REGIONAL_FAT.sub("", sentence)
            amount = (
                prefer_amount and section in {"results", "findings"}
                and (_AMOUNT.search(remaining) or _PAIRED_AMOUNT.search(remaining))
            )
            if (_FAT_MEASURE.search(remaining) and _MEASUREMENT.search(remaining)
                    or amount) and not _NOT_MEASURED.search(remaining):
                cue = {"outcome": "body_fat", "section": section, "quote": sentence}
                if not prefer_amount:
                    return cue
                if amount:
                    return {**cue, "amount_cue": True}
                first = first or cue
    return first


import claim_reference


def semantic_order(job):
    ranks = job["source"]["metadata"]["ranking_positions"]
    return ranks.get("cross_encoder", 10**9), ranks.get("bi_encoder", 10**9)


def screen_shortlist(claim, jobs, limit):
    ranked = sorted(jobs, key=semantic_order)
    if not body_fat_outcome(claim):  # stable sort keeps the model's order within each score
        ranked.sort(key=lambda job: -claim_reference.measured_score(claim, job["source"].get("text", "")))
    chosen = ranked[:limit]
    if not chosen or not body_fat_outcome(claim):
        return chosen

    def with_cue(job, cue):
        source = job["source"]
        return {
            **job,
            "source": {
                **source, "metadata": {**source["metadata"], "reported_outcome_cue": cue},
            },
        }

    # Only a magnitude in the outcome can upgrade the single reserved slot.
    # A large amount in the starting diet alone does not trigger it.
    prefer_amount = bool(re.search(MAGNITUDE_PATTERN, claim["outcome"], re.IGNORECASE))
    replacement, best_priority = None, 0
    for i, job in enumerate(ranked):
        if i >= limit and best_priority == (2 if prefer_amount else 1):
            break
        cue = reported_body_fat(job["source"]["text"], prefer_amount=prefer_amount)
        if not cue:
            continue
        candidate = with_cue(job, cue)
        if i < limit:
            chosen[i] = candidate
        priority = 2 if cue.get("amount_cue") else 1
        if priority > best_priority:
            best_priority = priority
            if i >= limit:
                replacement = candidate
    if replacement is not None:
        chosen[-1] = replacement
    return chosen


def main():
    from screen_relevance_batch import ranked_screen_jobs

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ranking-summary", required=True)
    parser.add_argument("--relocated", action="store_true",
                        help="Read an intact copy of the run around the ranking summary")
    parser.add_argument("--screen-top-k", type=int, default=3, choices=range(1, 11))
    args = parser.parse_args()
    jobs, _ = ranked_screen_jobs(args.ranking_summary, [], relocated=args.relocated)
    groups = {}
    for job in jobs:
        groups.setdefault(job["claim"]["claim_id"], []).append(job)

    def display(rows):
        metadata = [job["source"]["metadata"] for job in rows]
        return [
            {key: item[key] for key in ("pmid", "title", "ranking_positions", "reported_outcome_cue") if key in item}
            for item in metadata
        ]

    for cid, group in groups.items():
        print(json.dumps({
            "claim_id": cid,
            "available": len(group),
            "baseline": display(sorted(group, key=semantic_order)[:args.screen_top_k]),
            "with_outcome_cue": display(screen_shortlist(group[0]["claim"], group, args.screen_top_k)),
        }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
