#!/usr/bin/env python3
"""Add explicit source-coverage auditing to a *previously compact-upgraded* verifier.

Fails closed if local code differs from the inspected implementation. Backups are
created before every modification; saved experiments are never touched.
"""
from __future__ import annotations

import argparse
import ast
from datetime import datetime
from pathlib import Path
import shutil
import sys

MARKER = "Evidence coverage v2"
PATCHES = [
    (
        'def bounded_request(claim, cards, maximum):',
        'def bounded_request(claim, cards, maximum, *, include_screened_out=False):',
    ),
    (
        '    priority = _evidence_priority\n',
        '''    # Evidence coverage v2: screening is provisional, not an appraisal verdict.
    prompt += (
        " Treat a source's measured outcomes separately from whether its population, "
        "intervention, timing, or generality matches the EXACT claim. When a source "
        "reports an outcome, do not say there is no evidence for that outcome; "
        "state the scope and why it may not establish this particular claim. "
        "Avoid incomplete words and clipped sentences. Screening labels are not proof. "
    )
    priority = _evidence_priority
''',
    ),
    (
        r'''        (
            "generality",
            r"\b(?:always|never|everyone|everybody|all adults)\b",''',
        r'''        (
            # Explicitly test event timing, even when no numerical duration appears.
            "event_timing",
            r"\b(?:immediately\s+)?(?:after|before|upon|during)\s+(?:waking(?:\s+up)?|going\s+to\s+bed|bedtime|meals?|eating|exercise|workouts?|sleeping)\b",
            "Assess the claimed event timing separately from the general effect: ",
        ),
        (
            "generality",
            r"\b(?:always|never|everyone|everybody|all adults)\b",''',
    ),
    (
        '        if card.get("label") == "likely_unrelated":\n            continue',
        '        if card.get("label") == "likely_unrelated" and not include_screened_out:\n            continue',
    ),
    (
        '''        size = len(candidate[0].encode()) + len(json.dumps(candidate[1], separators=(",", ":")).encode())
        if size + output_limit + 512 <= context_limit:
            chosen.append(card)''',
        '''        # Evidence coverage v2. Context limits count TOKENS, not UTF-8 bytes.
        # Ollama offers no universally available tokenizer endpoint, so this is an
        # explicitly conservative estimate for English biomedical prose, NOT a
        # precise model token count. Include the JSON-schema cost and headroom.
        # If a model's reported prompt tokens challenge this estimate, do not
        # silently accept a possible truncation: review the source selection.
        payload_bytes = len(candidate[0].encode("utf-8")) + len(
            json.dumps(candidate[1], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        estimated_tokens = (payload_bytes * 2 + 4) // 5 + 256  # ~2.5 bytes/token + overhead
        if estimated_tokens + output_limit + 512 <= context_limit:
            chosen.append(card)''',
    ),
    (
        '''    binding = {"snapshot_sha256": snapshot_hash, "claim": claim,''',
        '''    binding = {"snapshot_sha256": snapshot_hash, "claim": claim,''',
    ),
    (
        '''    with exclusive_run(folder):
        state_path = folder / "state.json"''',
        '''    # Bind non-default audit policy into immutable verification state.
    if settings.get("include_screened_out"):
        binding["include_screened_out"] = True
    if settings.get("require_all"):
        binding["require_all"] = True
    with exclusive_run(folder):
        state_path = folder / "state.json"''',
    ),
    (
        '''        prompt, schema, refs, aliases = bounded_request(claim, row["sources"], settings["source_limit"])''',
        '''        prompt, schema, refs, aliases = bounded_request(
            claim, row["sources"], settings["source_limit"],
            include_screened_out=settings.get("include_screened_out", False),
        )
        if settings.get("require_all") and len(aliases) != len(row["sources"]):
            raise ValueError(
                "All-source verification requested, but only "
                f"{len(aliases)}/{len(row['sources'])} abstracts fit the request. "
                "No abstract was truncated. Increase the model context safely "
                "or split evidence into separately bound appraisal batches."
            )''',
    ),
    (
        '''        coverage = f"Bounded assessment of {len(selected)}/{len(selection)} available abstracts; all other sources remain unassessed in this draft. No full-text or exhaustive-search appraisal."''',
        '''        coverage = (
            f"Bounded assessment of {len(selected)}/{len(selection)} available abstracts; "
            "all other sources remain unassessed in this draft. "
            f"Provisional-screen bypass={bool(settings.get('include_screened_out'))}. "
            "No full-text or exhaustive-search appraisal."
        )''',
    ),
]


def patch(source: str) -> str:
    if MARKER in source:
        ast.parse(source)
        return source
    if "Compact biomedical appraisal v3" not in source:
        raise ValueError("Compact verification v1 upgrade marker not found; wrong script version")
    ast.parse(source)
    updated = source
    for i, (before, after) in enumerate(PATCHES):
        if before == after:
            continue
        occurrences = updated.count(before)
        if occurrences != 1:
            raise ValueError(f"Patch anchor {i+1} expected once, found {occurrences}: {before[:75]!r}")
        updated = updated.replace(before, after, 1)
    if updated == source:
        raise ValueError("No changes applied")
    ast.parse(updated)
    if patch(updated) != updated:
        raise AssertionError("Upgrade should be idempotent")
    return updated


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    file = args.repo_root.expanduser().resolve() / "scripts" / "prepare_assessment_draft.py"
    if not file.is_file():
        p.error(f"Missing source file {file}")
    source = file.read_text(encoding="utf-8")
    try:
        revised = patch(source)
    except (ValueError, SyntaxError) as e:
        print("REFUSED TO PATCH:", e, file=sys.stderr)
        return 2
    if revised == source:
        print("Already upgraded; no changes made")
        return 0
    if args.check:
        print("COMPATIBLE: evidence coverage v2 patch can be applied; no changes made")
        return 0
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = file.with_name(file.name + f".before-coverage-v2-{stamp}.bak")
    counter = 1
    while backup.exists():
        backup = file.with_name(file.name + f".before-coverage-v2-{stamp}-{counter}.bak")
        counter += 1
    shutil.copy2(file, backup)
    try:
        file.write_text(revised, encoding="utf-8")
        compile(file.read_text(encoding="utf-8"), str(file), "exec")
    except Exception:
        shutil.copy2(backup, file)
        raise
    print("UPDATED:", file)
    print("BACKUP:", backup)
    print("UPGRADE: explicit source-audit selection, estimated token budget, full-coverage guard")
    print("IMPORTANT: Use a NEW output directory. Previous hash-bound runs cannot be resumed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
