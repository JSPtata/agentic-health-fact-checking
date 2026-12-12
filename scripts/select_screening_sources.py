"""Reserve a screening slot for an abstract reporting the claimed outcome."""
import argparse
import json
import re


_BODY_FAT_OUTCOME = re.compile(
    r"\b(?:body[- ]fat|fat mass|(?:lose|lost|losing|loss of) (?:a lot of )?fat|fat loss)\b(?![- ]free)",
    re.IGNORECASE,
)
_HEADING = re.compile(
    r"\b(background|objectives?|aims?|purpose|(?:materials and )?methods|design|"
    r"(?:main )?outcome measures|results|findings|conclusions?)\s*:",
    re.IGNORECASE,
)
_FAT_MEASURE = re.compile(
    r"\b(?:body[- ]fat|fat mass)\b(?![- ]free)",
    re.IGNORECASE,
)
_MEASUREMENT = re.compile(
    r"\b(?:measur\w*|assess\w*|quantif\w*|chang\w*|reduc\w*|"
    r"decreas\w*|increas\w*|loss|lost|gain\w*|differ\w*|DXA|DEXA)\b",
    re.IGNORECASE,
)
_REGIONAL_FAT = re.compile(
    r"\b(?:abdominal|visceral|subcutaneous|trunk|hepatic|liver|"
    r"intrahepatic|regional)\s+(?:body[- ]fat|fat mass)\b",
    re.IGNORECASE,
)
_NOT_MEASURED = re.compile(
    r"\b(?:(?:body[- ]fat|fat mass)\s+(?:was |were |is )?not\s+(?:measured|assessed|reported)"
    r"|did not (?:measure|assess|report)\s+(?:body[- ]fat|fat mass))\b",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n\s*\n")


def reported_body_fat(abstract, *, results_only=False):
    """Find a measured or reported fat-mass cue within a structured abstract."""
    sections = {"results", "findings"}
    if not results_only:
        sections.update({"methods", "materials and methods", "outcome measures", "main outcome measures"})
    headings = list(_HEADING.finditer(abstract))
    for i, heading in enumerate(headings):
        section = heading[1].casefold()
        if section not in sections:
            continue
        end = headings[i + 1].start() if i + 1 < len(headings) else len(abstract)
        for sentence in _SENTENCE.split(abstract[heading.end():end].strip()):
            # A regional fat measure alone is a different outcome.
            remaining = _REGIONAL_FAT.sub("", sentence)
            if (_FAT_MEASURE.search(remaining) and _MEASUREMENT.search(remaining)
                    and not _NOT_MEASURED.search(remaining)):
                return {"outcome": "body_fat", "section": section, "quote": sentence}
    return None


def semantic_order(job):
    ranks = job["source"]["metadata"]["ranking_positions"]
    return ranks.get("cross_encoder", 10**9), ranks.get("bi_encoder", 10**9)


def screen_shortlist(claim, jobs, limit):
    ranked = sorted(jobs, key=semantic_order)
    chosen = ranked[:limit]
    if not chosen or not _BODY_FAT_OUTCOME.search(claim.get("outcome") or ""):
        return chosen

    def with_cue(job, cue):
        source = job["source"]
        return {
            **job,
            "source": {
                **source, "metadata": {**source["metadata"], "reported_outcome_cue": cue},
            },
        }

    # Keep the existing ranking within a group. When the default shortlist
    # already contains a measured outcome cue, keep all of its candidates.
    for i, job in enumerate(chosen):
        if cue := reported_body_fat(job["source"]["text"]):
            chosen[i] = with_cue(job, cue)
    if any("reported_outcome_cue" in job["source"]["metadata"] for job in chosen):
        return chosen

    for job in ranked[limit:]:
        if cue := reported_body_fat(job["source"]["text"]):
            return [*chosen[:-1], with_cue(job, cue)]
    return chosen


def main():
    from screen_relevance_batch import ranked_screen_jobs

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ranking-summary", required=True)
    parser.add_argument("--screen-top-k", type=int, default=3, choices=range(1, 11))
    args = parser.parse_args()
    jobs, _ = ranked_screen_jobs(args.ranking_summary, [])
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
