#!/usr/bin/env python3
"""Non-semantic, read-only evidence-quality gates for adjudication-ready *drafts*.

The checks are warnings, not proof of scientific correctness. Never approves a verdict.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

CLAIM_OUTCOMES = {
    # Cautious lexical bridges for *warning* generation only. NOT entailment rules.
    'circulation': ('blood flow', 'femoral blood flow', 'flow-mediated dilation', 'vascular function', 'circulatory'),
    'blood pressure': ('blood pressure', 'systolic', 'diastolic'),
    'sleep': ('sleep quality', 'sleep efficiency', 'sleep onset', 'insomnia'),
}


def normalized(s: str) -> str:
    return ' '.join(str(s).split())


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def inspect(draft: dict, selection: dict | None = None) -> dict:
    issues = []
    def issue(code: str, severity: str, detail: str, **context):
        issues.append({'code': code, 'severity': severity, 'detail': detail, **context})

    claim = (draft.get('claim') or {}).get('claim_text', '')
    source_map = draft.get('sources') or {}
    criteria = draft.get('criteria') or []
    gaps = draft.get('evidence_gaps') or []
    source_text = '\n'.join(str(x.get('text', '')) for x in source_map.values() if isinstance(x, dict)).casefold()

    if draft.get('workflow_status') != 'incomplete' or draft.get('proposed_verdict') is not None:
        issue('UNAPPROVED_OUTPUT_STATE', 'major', 'Verifier drafts must not have an approved workflow status or verdict')
    if not criteria or not source_map:
        issue('MISSING_EVIDENCE', 'major', 'No verifiable criteria or source abstracts in this draft')

    if selection is not None:
        selected = [s for s in selection.get('sources', []) if s.get('verification_scope') == 'selected_complete_abstract']
        if len(selected) != len(source_map):
            issue('SOURCE_COVERAGE_MISMATCH', 'major', 'Selected source count does not match draft sources', selected=len(selected), draft_sources=len(source_map))
        if len(selected) < len(selection.get('sources', [])):
            issue('INCOMPLETE_SNAPSHOT_COVERAGE', 'major', 'Some available snapshot abstracts were not assessed')

    review = draft.get('review') or {}
    if review.get('decision') != 'revise' or review.get('claim_requirements_complete') is not False:
        issue('MODEL_SELF_APPROVAL', 'major', 'Local verification draft should be blocked pending independent review')

    seen = set()
    for c in criteria:
        cid = c.get('criterion_id', '?')
        if cid in seen:
            issue('DUPLICATE_CRITERION', 'major', f'Duplicate criterion: {cid}')
        seen.add(cid)
        rationale = str(c.get('rationale', '')).strip()
        if not rationale or len(rationale) < 18:
            issue('WEAK_RATIONALE', 'review', f'{cid} rationale lacks explanatory detail')
        if re.search(r'(?:-|\b(?:and|or|of|for|the|in|with|from|non))$', rationale, re.I):
            issue('TRUNCATED_RATIONALE', 'major', f'{cid} appears cut off', excerpt=rationale[-90:])
        if (c.get('conclusion') in ('supported', 'refuted', 'mixed') and not c.get('citations')):
            issue('UNSUPPORTED_CONCLUSION', 'major', f'{cid} has an evidence-bearing conclusion with no quotation')
        for citation in c.get('citations') or []:
            sid, quote = citation.get('source_id'), citation.get('quote')
            article = source_map.get(sid)
            if not article or not isinstance(quote, str) or normalized(quote) not in normalized(article.get('text', '')):
                issue('UNTRACEABLE_QUOTE', 'major', f'{cid} quote does not appear verbatim in its cited abstract', source_id=sid)
        timing = re.search(r'\b(after waking(?: up)?|before bed|before meals?|after meals?|at bedtime)\b', str(c.get('wording', '')), re.I)
        if timing and c.get('role') == 'qualifier':
            if c.get('applicability') == 'direct' and not re.search(r'\b(waking|bedtime|before bed|after meals|before meals|upon waking)\b', source_text, re.I):
                issue('TIMING_DIRECTNESS_CONFLICT', 'review', f'{cid} claims direct timing evidence without apparent event-specific abstract data')
            if c.get('conclusion') == 'supported' and not re.search(r'\b(waking|bedtime|before bed|after meals|before meals|upon waking)\b', source_text, re.I):
                issue('TIMING_SUPPORT_CONFLICT', 'major', f'{cid} supports claimed timing that appears unstudied')
        if c.get('applicability') == 'direct' and c.get('role') == 'core' and re.search(r'\b(always|never|after waking(?: up)?|before bed)\b', claim, re.I):
            issue('WHOLE_CLAIM_DIRECTNESS_REVIEW', 'review', f'{cid} directness needs separate validation for claim timing/generality')

    if re.search(r'\b(after waking(?: up)?|before bed|before meals?|after meals?)\b', claim, re.I):
        if not any(c.get('role') == 'qualifier' and re.search(r'\b(after waking(?: up)?|before bed|before meals?|after meals?)\b', str(c.get('wording', '')), re.I) for c in criteria):
            issue('MISSING_EVENT_QUALIFIER', 'major', 'Claim event timing was not independently assessed')

    # Apparent source outcomes versus blanket negative statements: warning only.
    negative_fragments = [str(g) for g in gaps] + [str(draft.get('summary', ''))] + [str(c.get('rationale', '')) for c in criteria]
    for topic, terms in CLAIM_OUTCOMES.items():
        if topic not in claim.casefold():
            continue
        matches = [term for term in terms if term in source_text]
        if not matches:
            continue
        for fragment in negative_fragments:
            if not re.search(r'\b(?:no evidence|no (?:direct )?studies|not studied|no data|does not address)\b', fragment, re.I):
                continue
            if topic not in fragment.casefold() and not any(t in fragment.casefold() for t in terms):
                continue
            issue('POSSIBLE_OUTCOME_NEGATION', 'review', f'Blanket negative wording may ignore reported outcome-related measurements ({topic}); check whether this means no exact-claim evidence instead', excerpt=fragment[:180], related_source_terms=matches[:4])
    for c in criteria:
        if c.get('conclusion') == 'insufficient_evidence' and c.get('role') == 'core' and any(term in source_text for term in CLAIM_OUTCOMES.get('circulation', ())):
            if 'circulation' in claim.casefold():
                issue('PARTIAL_EVIDENCE_NEEDS_ACKNOWLEDGMENT', 'info', 'Core conclusion may be reasonable, but must acknowledge measured blood-flow outcomes separately from the exact timing/universality')
    if re.search(r'\(\s*\d+\s+words?\s*\)', str(draft.get('summary', '')), re.I):
        issue('META_SUMMARY', 'minor', 'Summary contains an irrelevant word-count artifact')

    return {
        'schema_version': 'verification-quality-gate-v3',
        'claim_id': (draft.get('claim') or {}).get('claim_id'),
        'draft_sha256': sha(json.dumps(draft, sort_keys=True, ensure_ascii=False).encode()),
        'issue_count': len(issues),
        'major_count': sum(e['severity'] == 'major' for e in issues),
        'issues': issues,
        'status': 'unapproved_requires_review',
        'limitations': 'Lexical risk checks and quotation traceability, NOT independent scientific truth validation or adjudication.',
    }
