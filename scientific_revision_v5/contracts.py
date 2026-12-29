"""Pure, testable contracts for a conservative scientific draft revision.

No medical inference is decided in this module: it protects provenance, immutable
claim/source identity, traceable citations, and unapproved review boundaries.
"""
from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from typing import Callable


CONCLUSIONS = ('supported', 'refuted', 'mixed', 'insufficient_evidence')
APPLICABILITY = ('direct', 'indirect', 'unclear')
STRENGTH = ('sufficient', 'limited')
OUTCOME_RELATIONS = (
    'target_measured', 'proxy_measured', 'mechanism_proposed',
    'unrelated_outcome', 'unclear',
)
NEXT_ACTIONS = ('targeted_retrieval', 'scientific_review', 'scope_clarification')
HEX64 = re.compile(r'^[a-f0-9]{64}$')
END_SENTENCE = re.compile(r'[.!?][\"\'\u2019\u201d)]?\s*$')


# A missing period alone does not imply truncation in structured LLM text.
# These common trailing fragments *can* indicate an incomplete sentence.
DANGLING_ENDING = re.compile(
    r'(?:\b(?:a|an|the|and|or|but|of|for|to|in|with|from|by|at|on|after|'
    r'before|if|than|as|that|which|while|not|because|between|including|'
    r'under|use|uses|using|post-wak)\b|[-,:;/\[(])\s*$', re.I
)
RESULTS_HEADING = re.compile(r'\b(?:results|findings)\s*:', re.I)
DURATION = re.compile(
    r'\b(\d+(?:\.\d+)?)\s*[-–]?\s*(min(?:ute)?s?|hours?|days?|weeks?|months?|years?)\b',
    re.I,
)
QUANTIFIED_FLOW = re.compile(
    r'\b(?:blood flow|flow[-– ]mediated dilation)\s+(?:by\s+)?\d+(?:\.\d+)?\s*%',
    re.I,
)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def norm(value: str) -> str:
    return ' '.join(value.split())


def _need(condition: bool, detail: str) -> None:
    if not condition:
        raise ValueError(detail)


def check_inputs(draft: dict, draft_bytes: bytes, selection: dict,
                 reviewer: dict) -> list[dict]:
    """Check hash identity and conservative workflow state, not truth."""
    _need(draft.get('schema_version') == 'adjudication-ready-v1', 'Unknown draft schema')
    _need(draft.get('workflow_status') == 'incomplete' and draft.get('proposed_verdict') is None,
          'Only incomplete unapproved drafts can be revised')
    _need((draft.get('review') or {}).get('decision') == 'revise', 'Draft was not awaiting review')
    _need((draft.get('review') or {}).get('claim_requirements_complete') is False,
          'Draft must not have self-approved claim coverage')
    claim = draft.get('claim') or {}
    _need(isinstance(claim.get('claim_id'), str) and bool(claim['claim_id']),
          'Missing claim ID')
    _need(isinstance(claim.get('claim_text'), str) and bool(claim['claim_text']),
          'Missing claim text')
    sources, criteria = draft.get('sources'), draft.get('criteria')
    _need(isinstance(sources, dict) and bool(sources), 'No source abstracts')
    _need(isinstance(criteria, list) and bool(criteria), 'No assessed criteria')
    ids = [c['criterion_id'] for c in criteria]
    _need(len(set(ids)) == len(ids) and any(c['role'] == 'core' for c in criteria),
          'Duplicate or coreless criteria')
    for sid, source in sources.items():
        _need(sid.startswith('PMID:'), 'Unsupported source identity: ' + sid)
        raw = source.get('text')
        expected = source.get('text_sha256')
        _need(isinstance(raw, str) and bool(raw) and isinstance(expected, str)
              and bool(HEX64.fullmatch(expected)) and digest(raw.encode()) == expected,
              'Source hash mismatch: ' + sid)
    for criterion in criteria:
        for cite in criterion.get('citations', []):
            sid, quote = cite.get('source_id'), cite.get('quote')
            _need(sid in sources and isinstance(quote, str) and
                  len(norm(quote)) >= 12 and norm(quote) in norm(sources[sid]['text']),
                  'Original draft has invalid citation for ' + criterion['criterion_id'])

    _need(isinstance(selection, dict) and isinstance(selection.get('sources'), list),
          'Missing source selection provenance')
    items = selection['sources']
    selected = [s for s in items if s.get('verification_scope') == 'selected_complete_abstract']
    selected_pmids = ['PMID:' + str(s.get('pmid')) for s in selected]
    _need(len(selected) == len(items) == len(sources) and
          len(set(selected_pmids)) == len(sources) and set(selected_pmids) == set(sources),
          'Require complete, identity-matched snapshot source coverage')
    _need(reviewer.get('draft_file_sha256') == digest(draft_bytes),
          'Reviewer is not bound to exact draft file bytes')
    _need(reviewer.get('status') == 'requires_human_scientific_review' and
          reviewer.get('adjudication_allowed') is False,
          'Unexpected reviewer approval/state')
    _need(reviewer.get('independent_expert_review') is False,
          'Do not silently convert a local-model review into expert review')
    findings = reviewer.get('reviewer_findings') or {}
    reviewed_ids = [c.get('criterion_id') for c in findings.get('criterion_reviews', [])]
    reviewed_sources = [s.get('source_id') for s in findings.get('source_reviews', [])]
    _need(len(reviewed_ids) == len(ids) and set(reviewed_ids) == set(ids),
          'Reviewer criterion coverage mismatch')
    _need(len(reviewed_sources) == len(sources) and set(reviewed_sources) == set(sources),
          'Reviewer source coverage mismatch')
    defects = []
    flags = [c['criterion_id'] for c in findings['criterion_reviews']
             if c.get('finding') != 'reasonably_calibrated']
    if flags and findings.get('overall_concern') == 'no_material_concerns_detected':
        defects.append({'code': 'REVIEWER_SELF_CONTRADICTION', 'detail':
                        'The prior reviewer flagged criteria but denied material concerns.'})
    for card in findings['source_reviews']:
        if not END_SENTENCE.search(str(card.get('rationale', '')).strip()):
            defects.append({'code': 'INCOMPLETE_REVIEWER_SOURCE_RATIONALE',
                            'source_id': card.get('source_id')})
    if not END_SENTENCE.search(str(findings.get('review_summary', '')).strip()):
        defects.append({'code': 'INCOMPLETE_REVIEWER_SUMMARY'})
    return defects


def _obj(props: dict) -> dict:
    return {'type': 'object', 'additionalProperties': False,
            'properties': props, 'required': list(props)}


def _enum(options) -> dict:
    return {'type': 'string', 'enum': list(options)}


def _string(maxlen: int) -> dict:
    return {'type': 'string', 'minLength': 1, 'maxLength': maxlen}

def build_request(
    draft: dict,
    reviewer: dict,
    anchor_fn: Callable[[str], dict],
    *,
    live_feedback=False
):
    """All original abstracts, controlled quote IDs, minimum previous-model influence."""
    refs = {}  # qid -> (PMID, exact original quote)
    docs = {}
    for index, (sid, source) in enumerate(sorted(draft['sources'].items()), 1):
        alias = 'D' + str(index)
        anchors = anchor_fn(source['text'])
        _need(isinstance(anchors, dict) and bool(anchors), 'Quote anchor generation failed')
        _need(''.join(anchors.values()) == source['text'],
              'Quote anchors must cover full unchanged source: ' + sid)
        numbered = {alias + '-' + key: value for key, value in anchors.items()}
        docs[alias] = {'source_id': sid, 'abstract_passages': numbered}
        for key, quote in numbered.items():
            _need(key not in refs, 'Duplicate quotation ID')
            refs[key] = (sid, quote)
    source_ids = sorted(draft['sources'])
    criterion_ids = [c['criterion_id'] for c in draft['criteria']]
    qids = list(refs)
    qlist = {'type': 'array', 'items': _enum(qids), 'minItems': 1, 'maxItems': 3}
    source_card = _obj({
        'source_id': _enum(source_ids),
        'outcome_relation': _enum(OUTCOME_RELATIONS),
        'measured_endpoint': _string(140),
        'reported_finding': _string(320),
        'study_context': _string(220),
        'timing': _string(150),
        'limitations': _string(230),
        'quote_ids': qlist,
    })
    criterion = _obj({
        'criterion_id': _enum(criterion_ids),
        'conclusion': _enum(CONCLUSIONS),
        'applicability': _enum(APPLICABILITY),
        'evidence_strength': _enum(STRENGTH),
        'rationale': _string(620),
        'quote_ids': qlist,
    })
    gap = _obj({'criterion_id': _enum(criterion_ids), 'gap': _string(150),
                'query_intent': _string(200)})
    schema = _obj({
        'source_appraisals': {'type':'array','items':source_card,
                             'minItems':len(source_ids),'maxItems':len(source_ids)},
        'criteria': {'type':'array','items':criterion,
                     'minItems':len(criterion_ids),'maxItems':len(criterion_ids)},
        'summary': _string(650),
        'evidence_gaps': {'type':'array','items':_string(220),'maxItems':6},
        'next_action': _enum(NEXT_ACTIONS),
        'targeted_gaps': {'type':'array','items':gap,'maxItems':5},
    })
    if live_feedback:
        review_objections = deepcopy(reviewer)
    else:
        prior = reviewer['reviewer_findings']

        review_objections = [
            {k: row.get(k) for k in ('criterion_id', 'finding', 'rationale')}
            for row in prior['criterion_reviews']
        ]
    request_data = {
        'claim': draft['claim'],
        'exact_claim_requirements': [{k:c[k] for k in ('criterion_id','wording','role')}
                                     for c in draft['criteria']],
        'original_criteria_to_reassess': [{k:c.get(k) for k in (
            'criterion_id','conclusion','applicability','evidence_strength','rationale')}
                                         for c in draft['criteria']],
        'reviewer_objections_may_be_wrong': review_objections,
        'full_evidence': docs,
    }
    instruction = (
        'SCIENTIFIC RECONCILIATION, UNAPPROVED. You are a correction candidate generator, NOT a medical authority. '
        'Treat previous verifier and reviewer statements as untrusted hypotheses. '
        + (
            'Address the supplied critical-review feedback. '
            if live_feedback
            else 'The reviewer is internally contradictory. '
        )
        + 'Use original complete evidence, not outside memory. Every claim part must be independently assessed. '
        'For each source classify ONLY the actual measured endpoint; distinguish blood flow from blood pressure, '
        'sleep quality, hypothetical mechanisms and unmeasured claims. Identify study design/population/intervention '
        'and duration/timing when present. A narrowly measured benefit may coexist with missing evidence for '
        'the exact time or population. Never say no evidence of an outcome if a study reports a narrower measurement. '
        'Never treat absence of reporting as proof of no effect. Treat proposed mechanisms as hypotheses. '
        'For each criterion use its exact ID, state the observed results, the applicability limitation, '
        'and why the full criterion is or is not supported, as one or more COMPLETE sentences. '
        'The core must address the underlying effect AND relevant qualifiers; qualifiers separately assess timing '
        'and generality. Use supplied quotation IDs only. DO NOT fabricate studies, findings, effects or source IDs. '
        'If evidence for a material claim restriction is missing or uncertain, next_action=targeted_retrieval and '
        'add a precise retrieval intent per gap; queries are proposals only, never reported search results. '
        'If wording cannot be operationalized, next_action=scope_clarification. Otherwise scientific_review. '
        'No final verdict, medical endorsement or self-approval. Return valid JSON only.\n'
    )
    return instruction + json.dumps(request_data, ensure_ascii=False, separators=(',', ':')), schema, refs


def _complete_sentence(text: object, description: str) -> str:
    _need(isinstance(text, str) and len(text.strip()) >= 18,
          description + ' missing or too short')
    clean = text.strip()
    # Complete evidence descriptions commonly omit a terminal full stop in JSON.
    # Neither auto-append punctuation nor silently repair the source statement.
    # Look instead for clear dangling phrases, leaving semantic completeness for
    # scientific review; this cannot prove a statement is not truncated.
    if not END_SENTENCE.search(clean):
        _need(not DANGLING_ENDING.search(clean),
              description + ' has a dangling ending (possibly truncated)')
    return clean


def decode_revision(value: dict, original: dict, refs: dict) -> tuple[dict, dict, dict, list]:
    """Reject wrong IDs/sources/truncation. Never infer scientific truth from quote presence."""
    _need(isinstance(value, dict) and set(value) == {
        'source_appraisals', 'criteria', 'summary','evidence_gaps',
        'next_action','targeted_gaps'}, 'Unexpected revision fields')
    sources = original['sources']
    existing = {c['criterion_id']: c for c in original['criteria']}
    source_cards, criteria = value['source_appraisals'], value['criteria']
    _need(isinstance(source_cards,list) and isinstance(criteria,list),
          'Revision source/criterion arrays missing')
    _need(len(source_cards)==len(sources) and
          [s.get('source_id') for s in source_cards] == sorted(sources),
          'Source appraisals must be in source ID order, exactly once')
    _need(len(criteria)==len(existing) and
          [c.get('criterion_id') for c in criteria] == list(existing),
          'Criteria must preserve original requirement order and IDs')
    def citations(ids: object, required_source: str|None = None) -> list:
        _need(isinstance(ids,list) and 1 <= len(ids) <= 3 and len(set(ids)) == len(ids),
              'Expected 1–3 distinct citation IDs')
        _need(all(isinstance(q,str) and q in refs for q in ids),
              'Fabricated/unknown quotation ID')
        if required_source is not None:
            _need(all(refs[q][0] == required_source for q in ids),
                  'Source appraisal cites wrong original abstract')
        return [{'source_id':refs[q][0], 'quote':refs[q][1]} for q in ids]
    for card in source_cards:
        _need(set(card)=={'source_id','outcome_relation','measured_endpoint',
                         'reported_finding','study_context','timing','limitations','quote_ids'},
              'Source appraisal shape changed')
        _need(card['outcome_relation'] in OUTCOME_RELATIONS,
              'Invalid source outcome relation')
        for key in ('measured_endpoint','reported_finding','study_context','timing','limitations'):
            _need(isinstance(card[key],str) and card[key].strip(),
                  'Missing ' + key)
        _complete_sentence(card['reported_finding'], 'Source reported finding')
        citations(card['quote_ids'], card['source_id'])
    revised = deepcopy(original)
    deltas=[]
    for old, update in zip(revised['criteria'], criteria):
        _need(set(update)=={'criterion_id','conclusion','applicability','evidence_strength',
                            'rationale','quote_ids'}, 'Criterion shape changed')
        _need(update['conclusion'] in CONCLUSIONS and
              update['applicability'] in APPLICABILITY and
              update['evidence_strength'] in STRENGTH, 'Unknown assessment label')
        _complete_sentence(update['rationale'], 'Criterion rationale ' + old['criterion_id'])
        citations_list = citations(update['quote_ids'])
        changes={}
        for key in ('conclusion','applicability','evidence_strength','rationale'):
            if old.get(key) != update[key]:
                changes[key]={'before':old.get(key),'after':update[key]}
            old[key] = update[key]
        if old.get('citations') != citations_list:
            changes['citations']={'before':old.get('citations', []),
                                  'after':citations_list}
        old['citations'] = citations_list
        if changes: deltas.append({'criterion_id':old['criterion_id'],'changes':changes})
    _complete_sentence(value['summary'], 'Summary')
    _need(isinstance(value['evidence_gaps'],list) and
          all(isinstance(g,str) and g.strip() for g in value['evidence_gaps']),
          'Invalid evidence gap list')
    _need(value['next_action'] in NEXT_ACTIONS, 'Unknown next action')
    gaps = value['targeted_gaps']
    _need(isinstance(gaps,list) and len(gaps) <= 5,
          'Invalid targeted gap list')
    _need(len({g.get('criterion_id') for g in gaps})==len(gaps),
          'Duplicate targeted gap criterion')
    for g in gaps:
        _need(set(g)=={'criterion_id','gap','query_intent'} and
              g['criterion_id'] in existing and
              all(isinstance(g[k],str) and g[k].strip() for k in ('gap','query_intent')),
              'Invalid retrieval intent')
    if value['next_action']=='targeted_retrieval':
        _need(bool(gaps), 'Retrieval action requires explicit target gaps')
    revised['summary'] = value['summary'].strip()
    # Preserve previously documented coverage caveat, independent of model response.
    immutable_gaps = [g for g in original.get('evidence_gaps', [])
                      if isinstance(g,str) and g.startswith('Bounded assessment of ')]
    revised['evidence_gaps'] = list(dict.fromkeys(value['evidence_gaps'] + immutable_gaps))
    revised['workflow_status']='incomplete'
    revised['proposed_verdict']=None
    # Installed project contract computes this after changes are validated.
    revised['review']={'decision':'revise','reviewer':'v5-model-revision-unapproved',
                       'method':'model','claim_requirements_complete':False,
                       'assessment_sha256':None,
                       'unresolved_objections':[{'severity':'major','problem':
                           'Revised scientific interpretation requires a new independent scientific review.'}]}
    ledger = {'schema_version':'source-evidence-ledger-v5',
              'source_appraisals': [{**card, 'citations':citations(card['quote_ids'],card['source_id'])}
                                    for card in source_cards],
              'scope':'Model-extracted appraisal proposals only; neither primary-data verification nor medical truth.'}
    plan={'schema_version':'targeted-evidence-plan-v5',
          'next_action':value['next_action'],
          'targeted_gaps':gaps,
          'status':'proposed_not_executed',
          'adjudication_allowed':False}
    return revised, ledger, plan, deltas


def _durations(text: str) -> set[tuple[str, str]]:
    return {(amount, unit.casefold().rstrip('s')[:3]) for amount, unit in DURATION.findall(text)}


def _appraisal_flags(card: dict, source: str, circulation_claim: bool) -> list[dict]:
    quotes = [norm(item['quote']) for item in card['citations']]
    source = norm(source)
    heading = RESULTS_HEADING.search(source)
    issues = []

    def flag(code, detail):
        issues.append({'code': code, 'severity': 'review', 'source_id': card['source_id'],
                       'detail': detail})

    if heading and all(quote in source[:heading.start()] for quote in quotes):
        flag('RESULTS_CITATION_NEEDED',
             'All selected quotations precede the abstract results. Cite the passages reporting the finding.')

    if _durations(card['timing']) - _durations(source):
        flag('DURATION_NOT_FOUND_IN_SOURCE',
             'At least one stated duration has no literal match in this abstract. Verify its attribution.')

    if (circulation_claim and card['outcome_relation'] == 'mechanism_proposed'
            and any(QUANTIFIED_FLOW.search(quote) for quote in quotes)):
        flag('QUANTIFIED_VASCULAR_RESULT_REQUIRES_CHECK',
             'The quotation reports a quantified vascular result. Distinguish the measured endpoint from proposed mechanisms.')
    return issues


def risk_flags(revised: dict, ledger: dict) -> list[dict]:
    """Non-semantic red flags only; evidence direction remains a human judgement."""
    issues=[]
    claim=revised['claim']['claim_text'].casefold()
    core = [c for c in revised['criteria'] if c['role']=='core']
    circulation_claim = 'circulation' in claim or 'blood flow' in claim
    if circulation_claim:
        flow = [card for card in ledger['source_appraisals']
                if re.search(r'\b(?:blood flow|femoral blood flow|flow-mediated dilation)\b',
                             ' '.join(c['quote'] for c in card['citations']), re.I)]
        for criterion in core:
            rationale = criterion['rationale']
            if flow and not re.search(r'\b(?:blood flow|vascular|flow-mediated|circulat)\w*',rationale,re.I):
                issues.append({'code':'CORE_OMITS_CIRCULATION_OUTCOME',
                               'severity':'major','criterion_id':criterion['criterion_id'],
                               'detail':'Quoted source discusses blood flow but core explanation does not acknowledge it.'})
            if flow and re.search(r'\bno (?:evidence|study|studies|data)\b.{0,55}\b(?:circulation|blood flow)\b',rationale,re.I):
                issues.append({'code':'BROAD_NEGATION_OF_REPORTED_OUTCOME',
                               'severity':'major','criterion_id':criterion['criterion_id'],
                               'detail':'Check blanket no-evidence statement against narrower blood-flow result.'})
    for card in ledger['source_appraisals']:
        issues.extend(_appraisal_flags(
            card, revised['sources'][card['source_id']]['text'], circulation_claim,
        ))
        citations_text=' '.join(c['quote'] for c in card['citations']).casefold()
        if (card['outcome_relation']=='target_measured' and
                not bool(re.search(r'\b(?:measured|result|reduced|improved|increased|blood flow|circulation|blood pressure)\b', citations_text))):
            # Not a semantic decision; when no recognisable indicator, ask for review.
            issues.append({'code':'TARGET_MEASUREMENT_NEEDS_MANUAL_CHECK','severity':'review',
                           'source_id':card['source_id']})
    return issues
