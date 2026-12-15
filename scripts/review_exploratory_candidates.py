"""Attach reviewed screening dispositions to a saved exploratory PubMed run."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re


DISPOSITIONS = {
    "candidate_for_appraisal": "Candidate for appraisal",
    "background": "Background",
    "excluded": "Excluded",
    "unreviewed": "Awaiting review",
    "abstract_unavailable": "Abstract unavailable",
}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def build_review(snapshot_bytes, notes_bytes):
    snapshot, notes = json.loads(snapshot_bytes), json.loads(notes_bytes)
    if snapshot.get("profile") != "exploratory-outcome-retrieval-v1":
        raise ValueError("Expected a saved exploratory retrieval snapshot")
    if notes.get("profile") != "exploratory-screening-notes-v1":
        raise ValueError("Expected exploratory screening notes")
    claim = snapshot["claim"]
    if notes["claim_id"] != claim["claim_id"]:
        raise ValueError("Screening notes belong to a different claim")

    abstracts = {}
    for candidate in snapshot["candidates"]:
        pmid, abstract = candidate["pmid"], candidate["abstract"]
        if not re.fullmatch(r"[1-9][0-9]*", pmid) or pmid in abstracts:
            raise ValueError(f"Invalid or duplicate candidate PMID {pmid}")
        if candidate["abstract_sha256"] != sha256(abstract.encode("utf-8")):
            raise ValueError(f"Abstract hash mismatch for PMID {pmid}")
        abstracts[pmid] = candidate

    available_pairs = {
        (search["query"], pmid) for search in snapshot["searches"]
        for pmid in search["usable_pmids"]
    }
    reviews = {}
    for item in notes["reviews"]:
        pair = (item["query"], item["pmid"])
        if pair not in available_pairs or pair in reviews:
            raise ValueError(f"Unknown or duplicate query and PMID pair {pair}")
        if item["disposition"] not in {"candidate_for_appraisal", "background", "excluded"}:
            raise ValueError(f"Invalid screening disposition for PMID {item['pmid']}")
        quote = item["quote"].strip()
        if not quote or quote not in abstracts[item["pmid"]]["abstract"]:
            raise ValueError(f"Review quote was not found in PMID {item['pmid']}")
        if not item["reason"].strip():
            raise ValueError(f"Missing screening reason for PMID {item['pmid']}")
        reviews[pair] = {key: item[key] for key in ("disposition", "reason", "quote")}

    searches = []
    for search in snapshot["searches"]:
        query = search["query"]
        returned_pmids = search["returned_pmids"]
        usable_pmids = {
            pmid for pmid in returned_pmids
            if pmid in abstracts and abstracts[pmid]["abstract"].strip()
        }
        if set(search["usable_pmids"]) != usable_pmids or len(set(returned_pmids)) != len(returned_pmids):
            raise ValueError("Saved PubMed hits and available abstracts differ")
        entries = []
        for pmid in returned_pmids:
            if not re.fullmatch(r"[1-9][0-9]*", pmid):
                raise ValueError(f"Invalid returned PMID {pmid}")
            candidate = abstracts.get(pmid, {})
            default = "unreviewed" if pmid in usable_pmids else "abstract_unavailable"
            entries.append({
                "pmid": pmid,
                "title": candidate.get("title", ""),
                "abstract_sha256": candidate.get("abstract_sha256"),
                **reviews.get((query, pmid), {"disposition": default}),
            })
        searches.append({
            **search, "entries": entries,
            "disposition_counts": dict(Counter(row["disposition"] for row in entries)),
        })
    return {
        "profile": "exploratory-screening-report-v1",
        "status": "claim_clarification_required",
        "verdict": None,
        "claim": claim,
        "exploratory_sha256": sha256(snapshot_bytes),
        "screening_notes_sha256": sha256(notes_bytes),
        "searches": searches,
    }


def markdown(report):
    lines = [
        "# Exploratory PubMed screening", "",
        f"Claim `{report['claim']['claim_id']}`", "",
        "Status `claim_clarification_required`. The verdict remains pending.", "",
        report["claim"]["claim_text"], "",
        "Screening describes how each abstract relates to a possible interpretation.",
        "",
    ]
    for search in report["searches"]:
        lines.extend([
            f"## {search['interpretation']}", "",
            f"Search for “{search['ambiguous_phrase']}” in relation to {search['exposure']}.",
            f"PubMed reported {search['total_matches']} matches and returned {len(search['entries'])} PMIDs.", "",
            f"`{search['query']}`", "",
        ])
        counts = search["disposition_counts"]
        if counts:
            lines.extend([
                " | ".join(f"{label} **{counts.get(key, 0)}**" for key, label in DISPOSITIONS.items()),
                "",
            ])
        if not search["entries"]:
            lines.extend(["No PMIDs were returned for this search.", ""])
        for row in search["entries"]:
            label = DISPOSITIONS[row["disposition"]]
            lines.append(f"- **{label}** · [PMID {row['pmid']}](https://pubmed.ncbi.nlm.nih.gov/{row['pmid']}/) {row['title']}")
            if "reason" in row:
                lines.extend([f"  - {row['reason']}", f"  - “{row['quote']}”"])
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="Saved exploratory-retrieval.json")
    parser.add_argument("--notes", required=True, type=Path, help="Screening notes with per-query dispositions")
    parser.add_argument("--out-dir", required=True, type=Path, help="A new directory for the JSON and Markdown reports")
    args = parser.parse_args()
    try:
        report = build_review(args.snapshot.read_bytes(), args.notes.read_bytes())
        rendered = markdown(report)
        args.out_dir.mkdir()
        (args.out_dir / "screening-report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
        )
        destination = args.out_dir / "screening-report.md"
        destination.write_text(rendered, encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(2, f"Exploratory screening report stopped: {error}\n")
    print(destination)


if __name__ == "__main__":
    main()
