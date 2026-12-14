"""Audit body-fat reporting and replay shortlists from saved PubMed evidence."""
import argparse
from contextlib import redirect_stdout
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from select_screening_sources import (
    body_fat_outcome,
    reported_body_fat,
    screen_shortlist,
    semantic_order,
)


def audit(evidence_path, ranking_summary=None, *, relocated=False, top_k=3):
    raw = evidence_path.read_bytes()
    digest = sha256(raw).hexdigest()
    packet, = json.loads(raw)["claims"]
    claim = {key: value for key, value in packet.items() if key != "evidence"}
    if not body_fat_outcome(claim):
        raise ValueError("Expected a single claim with a body-fat outcome")

    seen, abstracts, cues = set(), {}, {}
    for article in packet["evidence"]:
        pmid = str(article["pmid"])
        abstract = article["abstract"]
        if not re.fullmatch(r"[1-9][0-9]*", pmid) or pmid in seen:
            raise ValueError("Invalid or duplicate PMID: " + pmid)
        seen.add(pmid)
        if sha256(abstract.encode("utf-8")).hexdigest() != article["abstract_sha256"]:
            raise ValueError("Abstract hash mismatch for PMID " + pmid)
        if not abstract.strip():
            continue
        abstracts[pmid] = abstract
        if cue := reported_body_fat(abstract, prefer_amount=True):
            cues[pmid] = {"pmid": pmid, "title": article["title"], **cue}

    report = {
        "profile": "body-fat-evidence-audit-v1",
        "claim": claim,
        "evidence_sha256": digest,
        "detector_sha256": sha256(
            Path(__file__).with_name("select_screening_sources.py").read_bytes()
        ).hexdigest(),
        "usable_abstracts": len(abstracts),
        "body_fat_cues": len(cues),
        "numerical_cue_pmids": [pmid for pmid, cue in cues.items() if cue.get("amount_cue")],
        "cues": list(cues.values()),
        "shortlist_replay": None,
        "scope": (
            "Lexical cues from saved abstracts. Screening and scientific appraisal "
            "are separate. No model calls or verdicts."
        ),
    }
    if ranking_summary is not None:
        from screen_relevance_batch import ranked_screen_jobs

        # The shared loader emits validation diagnostics. Keep JSON on stdout.
        with redirect_stdout(sys.stderr):
            jobs, fingerprints = ranked_screen_jobs(
                ranking_summary, [], relocated=relocated
            )
        if (digest not in fingerprints.values()
                or any(job["claim"] != claim for job in jobs)
                or {job["source"]["metadata"]["pmid"]: job["source"]["text"]
                    for job in jobs} != abstracts):
            raise ValueError("Ranking and supplied evidence belong to different snapshots")

        def describe(shortlist):
            entries = []
            for job in shortlist:
                meta = job["source"]["metadata"]
                pmid = meta["pmid"]
                entries.append({
                    "pmid": pmid,
                    "title": meta["title"],
                    "rank": meta["ranking_positions"],
                    "numerical_cue": bool(cues.get(pmid, {}).get("amount_cue")),
                })
            return entries

        report["shortlist_replay"] = {
            "ranking_summary_sha256": fingerprints[str(ranking_summary.resolve())],
            "screen_top_k": top_k,
            "semantic_baseline": describe(sorted(jobs, key=semantic_order)[:top_k]),
            "outcome_aware": describe(screen_shortlist(claim, jobs, top_k)),
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence_input", type=Path)
    parser.add_argument("--ranking-summary", type=Path)
    parser.add_argument("--relocated", action="store_true",
                        help="Read a copied ranking and evidence directory with its original layout")
    parser.add_argument("--screen-top-k", type=int, default=3, choices=range(1, 11))
    args = parser.parse_args()
    if args.relocated and args.ranking_summary is None:
        parser.error("--relocated requires --ranking-summary")
    try:
        report = audit(args.evidence_input, args.ranking_summary,
                       relocated=args.relocated, top_k=args.screen_top_k)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(2, f"Audit stopped: {error}\n")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
