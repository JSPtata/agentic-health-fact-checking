#!/usr/bin/env python3
"""Isolated, auditable evidence coverage test using local Ollama only.

Includes triaged-out sources only when --include-screened-out is explicit.
--require-all refuses to make a model call if any of the supplied sources
would be omitted. Existing benchmark snapshots remain read-only.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

# The model backend must not silently switch to paid Gemini.
os.environ["HEALTH_MODEL_BACKEND"] = "ollama"
os.environ.pop("GEMINI_API_KEY", None)


def inspect_selection(rows, aliases, maximum, include_screened_out):
    selected_ids = {card["source_id"] for card in aliases.values()}
    count = len(selected_ids)
    print("SELECTED_ABSTRACTS:", count, "/", len(rows), "| maximum:", maximum)
    print("SELECTION_POLICY:", "all-screen-labels-audited" if include_screened_out else "screened-eligible-only")
    for card in rows:
        selected = card["source_id"] in selected_ids
        label = card.get("label")
        if selected:
            reason = "selected"
        elif label == "likely_unrelated" and not include_screened_out:
            reason = "excluded_by_provisional_screen"
        elif count >= maximum:
            reason = "source_limit_or_context_budget"
        else:
            reason = "context_budget"
        print("  SOURCE:", card["source"]["metadata"]["pmid"],
              "| label:", label, "|", reason)
    return count


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--source-limit", type=int, default=3)
    ap.add_argument("--model", default="qwen3:4b")
    ap.add_argument("--include-screened-out", action="store_true",
                    help="Audit all supplied abstracts, including those triaged out by provisional screening")
    ap.add_argument("--require-all", action="store_true",
                    help="Fail before model call unless EVERY snapshot abstract is selected")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.source_limit < 1 or args.source_limit > 30:
        ap.error("--source-limit must be in 1..30")
    if args.require_all and not args.include_screened_out:
        ap.error("--require-all needs --include-screened-out (otherwise screening can exclude sources)")
    if not (ROOT / "scripts" / "prepare_assessment_draft.py").is_file():
        ap.error("Extract this kit directly inside the project repository")
    source = args.snapshot.expanduser().resolve()
    out = args.out_dir.expanduser().resolve()
    if not source.is_file():
        ap.error(f"Snapshot file not found: {source}")
    if out == source.parent or source.is_relative_to(out):
        ap.error("Refusing to modify snapshot or its containing folder")
    if out == source.parent / "verification":
        ap.error("Refusing original benchmark verification folder")
    from prepare_assessment_draft import snapshot_claims, bounded_request, bounded_snapshot_draft
    rows, _, _ = snapshot_claims(source)
    if len(rows) != 1:
        ap.error(f"Expected exactly one claim; found {len(rows)}")
    row = next(iter(rows.values()))
    claim = row["claim"]
    prompt, schema, refs, aliases = bounded_request(
        claim, row["sources"], args.source_limit,
        include_screened_out=args.include_screened_out,
    )
    print("CLAIM:", claim["claim_id"], "|", claim["claim_text"])
    count = inspect_selection(row["sources"], aliases, args.source_limit,
                              args.include_screened_out)
    prompt_bytes = len(prompt.encode("utf-8"))
    schema_bytes = len(json.dumps(schema, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    estimated = ((prompt_bytes + schema_bytes) * 2 + 4) // 5 + 256
    print("PROMPT_CHARS:", len(prompt), "| SCHEMA_BYTES:", schema_bytes,
          "| QUOTATION_IDS:", len(refs), "| ESTIMATED_INPUT_TOKENS:", estimated)
    print("BACKEND: local Ollama only; Gemini environment disabled")
    if args.require_all and count != len(row["sources"]):
        print("STATUS: coverage_incomplete; refusing model call; no files changed")
        return 3
    if args.dry_run:
        print("STATUS: dry_run_ok (no model calls, no files modified)")
        return 0
    if out.exists() and not (out / "state.json").exists() and any(out.iterdir()):
        ap.error("Nonempty folder without a checkpoint; choose a fresh --out-dir")
    from screen_relevance_batch import model_digest
    settings = {
        "model": args.model,
        "model_digest": model_digest(args.model),
        "source_limit": args.source_limit,
        "include_screened_out": args.include_screened_out,
        "require_all": args.require_all,
        "remaining": [1], "paused": False,
    }
    result = bounded_snapshot_draft(source, claim, out, settings)
    print("RESULT:", json.dumps(result, indent=2))
    print("NEW_MODEL_CALLS:", 1 - settings["remaining"][0])
    print("VERIFICATION_FOLDER:", out)
    return 0 if result.get("draft_path") else 2


if __name__ == "__main__":
    raise SystemExit(main())
