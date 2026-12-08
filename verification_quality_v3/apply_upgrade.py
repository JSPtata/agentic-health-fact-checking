#!/usr/bin/env python3
"""Fail-closed, backed-up prompt calibration upgrade for installed Coverage v2."""
from __future__ import annotations

import argparse
import ast
from datetime import datetime
from pathlib import Path
import shutil
import sys

MARKER = 'Claim-evidence calibration v3'
OLD = '''    # Evidence coverage v2: screening is provisional, not an appraisal verdict.
    prompt += (
        " Treat a source's measured outcomes separately from whether its population, "
        "intervention, timing, or generality matches the EXACT claim. When a source "
        "reports an outcome, do not say there is no evidence for that outcome; "
        "state the scope and why it may not establish this particular claim. "
        "Avoid incomplete words and clipped sentences. Screening labels are not proof. "
    )
'''
NEW = '''    # Claim-evidence calibration v3. A schema-valid model response is not reviewed evidence.
    prompt += (
        " Build an evidence-to-claim distinction for EACH criterion: observed outcome, "
        "study population, exposure/intervention, timing, and recommendation strength. "
        "Separate [a study reports X] from [X supports the exact statement]. "
        "If an abstract reports a related measured outcome, acknowledge it explicitly; "
        "do NOT claim that NO evidence for that outcome exists. Specify why the study's "
        "context, population, intervention or timing may limit applicability. "
        "Label only a hypothesized mechanism as hypothesis, never an observed endpoint; "
        "do not treat a proxy (for example blood pressure instead of tissue blood flow) "
        "as an identical measured endpoint. Do not infer universal guidance from a "
        "small, restricted, or non-randomized study or from a review. "
        "For event-timing criteria, direct applicability needs actual evidence of that "
        "time/event; generic exercise studies cannot establish a morning-specific effect. "
        "A core claim with unstudied timing or universal language is not directly "
        "supported in full even if a narrower physiological effect was reported. "
        "Cite actual source quotations for supported, refuted, and mixed conclusions. "
        "Do not confuse absence of evidence with evidence of absence. "
        "Write complete brief sentences without clipped words, ellipses, or word counts. "
        "Do not force a verdict; leave approval and adjudication to later review. "
    )
'''


def patch(source: str) -> str:
    ast.parse(source)
    if MARKER in source:
        return source
    if 'Evidence coverage v2' not in source or 'Compact biomedical appraisal v3' not in source:
        raise ValueError('Expected locally installed Compact v1 + Coverage v2; refusing unknown version')
    if source.count(OLD) != 1:
        raise ValueError('Existing Coverage v2 calibration text differs; refusing unsafe patch')
    new = source.replace(OLD, NEW, 1)
    # Reject a structural drift in the verified citation decoder as well.
    anchor = '''        item = dict(raw)
        requirement = requirements[item.pop("requirement_id")]
'''
    replacement = '''        item = dict(raw)
        # v3: positive/mixed scientific claims MUST cite at least one supplied anchor.
        if item.get("conclusion") in ("supported", "refuted", "mixed") and not item.get("quote_ids"):
            raise ValueError("Evidence-bearing criterion is missing its supporting citation")
        requirement = requirements[item.pop("requirement_id")]
'''
    if new.count(anchor) != 1:
        raise ValueError('Citation decoder structure differs; refusing unsafe patch')
    new = new.replace(anchor, replacement, 1)
    ast.parse(new)
    assert patch(new) == new
    return new


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo-root', type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument('--check', action='store_true')
    a = p.parse_args()
    path = a.repo_root.resolve() / 'scripts' / 'prepare_assessment_draft.py'
    if not path.is_file():
        p.error(f'Missing project file: {path}')
    try:
        original = path.read_text(encoding='utf-8')
        result = patch(original)
    except (ValueError, SyntaxError) as exc:
        print('REFUSED:', exc, file=sys.stderr)
        return 2
    if result == original:
        print('ALREADY_APPLIED: v3 changes present; no modifications')
        return 0
    if a.check:
        print('COMPATIBLE: quality v3 calibration patch ready; no modifications')
        return 0
    now = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    backup = path.with_name(path.name + '.before-quality-v3-' + now + '.bak')
    shutil.copy2(path, backup)
    try:
        path.write_text(result, encoding='utf-8')
        compile(path.read_text(encoding='utf-8'), str(path), 'exec')
    except BaseException:
        shutil.copy2(backup, path)
        raise
    print('UPDATED:', path)
    print('BACKUP:', backup)
    print('CHANGES: citation-required positive/mixed criteria; semantic calibration of timing, effect and evidence gaps')
    print('EXISTING RESULTS: untouched; future verification must use a fresh output directory')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
