#!/usr/bin/env python3
"""Run ONE existing screening snapshot through local Ollama verification only.

No retrieval, screening, ranking, transcript parsing, Gemini, or adjudication.
Use a NEW out-dir; resumable verification attempts remain inside that directory.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

# Hard guard: never contact Gemini even if the parent shell used it previously.
os.environ["HEALTH_MODEL_BACKEND"] = "ollama"
os.environ.pop("GEMINI_API_KEY", None)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", required=True, type=Path, help="Existing screening-snapshot.json")
    ap.add_argument("--out-dir", required=True, type=Path, help="New isolated verification folder")
    ap.add_argument("--model", default="qwen3:4b")
    ap.add_argument("--source-limit", type=int, choices=(1, 2, 3), default=1)
    ap.add_argument("--dry-run", action="store_true", help="Validate prompt and schema, no Ollama call")
    args = ap.parse_args()

    if not SCRIPTS.is_dir():
        ap.error(f"Could not locate repo scripts/: {SCRIPTS}")
    snapshot = args.snapshot.expanduser().resolve()
    folder = args.out_dir.expanduser().resolve()
    if not snapshot.is_file():
        ap.error(f"Snapshot does not exist: {snapshot}")
    if folder == snapshot.parent / "verification":
        ap.error("Refusing to use the benchmark's original verification directory")
    if snapshot.is_relative_to(folder):
        ap.error("Do not place the snapshot inside the test output directory")

    from prepare_assessment_draft import snapshot_claims, bounded_request, bounded_snapshot_draft
    rows, digest, historical = snapshot_claims(snapshot)
    if len(rows) != 1:
        ap.error(f"Expected a one-claim snapshot, got {len(rows)}")
    row = next(iter(rows.values()))
    claim = row["claim"]
    prompt, schema, refs, aliases = bounded_request(claim, row["sources"], args.source_limit)
    print("CLAIM:", claim["claim_id"], "|", claim["claim_text"])
    print("SELECTED_ABSTRACTS:", len(aliases), "/", len(row["sources"]))
    print("REQUIREMENTS:", schema["properties"]["criteria"].get("minItems", 0))
    print("PROMPT_CHARS:", len(prompt), "| QUOTATION_IDS:", len(refs))
    print("BACKEND: Ollama only; Gemini environment disabled")
    if args.dry_run:
        print("STATUS: dry_run_ok (no model calls, no files modified)")
        return 0

    if folder.exists() and not (folder / "state.json").exists():
        if any(folder.iterdir()):
            ap.error("Nonempty folder without a verification checkpoint; use a new --out-dir")

    from screen_relevance_batch import model_digest
    digest = model_digest(args.model)
    settings = {
        "model": args.model, "model_digest": digest,
        "source_limit": args.source_limit,
        "remaining": [1], "paused": False,
    }
    result = bounded_snapshot_draft(snapshot, claim, folder, settings)
    print("RESULT:", json.dumps(result, indent=2))
    print("NEW_MODEL_CALLS:", 1 - settings["remaining"][0])
    print("VERIFICATION_FOLDER:", folder)
    return 0 if result.get("draft_path") else 2


if __name__ == "__main__":
    raise SystemExit(main())
