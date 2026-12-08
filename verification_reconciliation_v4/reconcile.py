#!/usr/bin/env python3
"""Read-only source-grounded reconciliation of v2 draft with v3 reviewer report.

Flags hypotheses for human inspection; never determines clinical truth or verdict.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re


def digest(b): return hashlib.sha256(b).hexdigest()

def norm(s): return ' '.join(str(s).casefold().split())

def terminal_fragment(s):
    s = str(s).strip()
    return bool(re.search(r'\b(?:the|a|an|of|and|or|with|for|in|to|not|from|after|before|use|all|non-|post-wak|post-waking|were)$', s, re.I)) or (bool(s) and s[-1] not in '.!?;:')


def check(draft, report):
    findings = []
    def flag(code, severity, note, **extra): findings.append(dict(code=code,severity=severity,note=note,**extra))
    if report.get('draft_file_sha256') is None:
        flag('MISSING_DRAFT_BINDING','major','Review has no draft file hash')
    criteria = {c['criterion_id']:c for c in draft['criteria']}
    reviews = (report.get('reviewer_findings') or {}).get('criterion_reviews', [])
    flagged = set(report.get('flagged_criterion_ids', []))
    review_ids = {c.get('criterion_id') for c in reviews}
    if review_ids != set(criteria):
        flag('REVIEW_COVERAGE_MISMATCH','major','Reviewer does not cover each verifier criterion exactly once')
    if flagged and (report.get('reviewer_findings') or {}).get('overall_concern') == 'no_material_concerns_detected':
        flag('OVERALL_CONCERN_CONTRADICTION','major','Reviewer reports flags but claims no material concerns')
    for c in draft['criteria']:
        cid = c['criterion_id']; rat = c.get('rationale','')
        if terminal_fragment(rat):
            flag('POSSIBLY_INCOMPLETE_VERIFIER_RATIONALE','review','Verify that rationale is complete',criterion_id=cid,excerpt=rat[-110:])
        # Only a source-grounded cue. The claimed link between a number and a
        # particular intervention still requires scientific interpretation.
        if c.get('role') == 'core' and 'circulation' in norm(draft['claim']['claim_text']):
            citations = [q.get('quote','') for q in c.get('citations',[])]
            measured = [q for q in citations if re.search(r'\b(?:femoral blood flow|flow-mediated dilation|vascular function)\b',q,re.I)]
            if measured and not re.search(r'\b(?:blood flow|flow-mediated|vascular function|circulation)\b',rat,re.I):
                flag('CORE_OMITS_CITED_FLOW_FINDING','major','Core rationale omits the blood-flow outcomes present in its own quotations',criterion_id=cid,quotes=measured[:2])
    source_map = draft.get('sources',{})
    for card in (report.get('reviewer_findings') or {}).get('source_reviews',[]):
        sid=card.get('source_id'); text=source_map.get(sid,{}).get('text','')
        if not text:
            flag('REVIEW_SOURCE_UNKNOWN','major','Reviewer source not present in draft',source_id=sid)
            continue
        rat=card.get('rationale','')
        if terminal_fragment(rat):
            flag('POSSIBLY_INCOMPLETE_REVIEW_RATIONALE','review','Reviewer explanation may end mid-sentence',source_id=sid,excerpt=rat[-100:])
        if ('sleep' in norm(text) and 'blood flow' not in norm(text) and 'femoral' not in norm(text)
            and card.get('evidence_type') == 'measured_related_outcome'
            and 'circulation' in norm(draft['claim']['claim_text'])):
            flag('RELATED_OUTCOME_CLASSIFICATION_REVIEW','review','Sleep outcomes are not circulation measurements; check classification',source_id=sid)
    for r in reviews:
        if terminal_fragment(r.get('rationale','')):
            flag('POSSIBLY_INCOMPLETE_CRITERION_REVIEW','review','Criterion review explanation may be truncated',criterion_id=r.get('criterion_id'),excerpt=r.get('rationale','')[-100:])
        c = criteria.get(r.get('criterion_id'))
        if c and re.search(r'\b(always|never|everybody|everyone)\b',c.get('wording',''),re.I) and r.get('finding')=='timing_or_context_mismatch':
            flag('GENERALITY_MISLABEL_REVIEW','info','An absolute-wording objection may be valid, but timing_or_context_mismatch is unspecific for this criterion',criterion_id=r.get('criterion_id'))
    summary = (report.get('reviewer_findings') or {}).get('review_summary','')
    if terminal_fragment(summary):
        flag('POSSIBLY_TRUNCATED_REVIEW_SUMMARY','review','Review summary appears incomplete',excerpt=summary[-110:])
    return {'schema_version':'verification-reconciliation-v4','claim_id':draft['claim']['claim_id'],
            'status':'blocked_for_scientific_reconciliation','adjudication_allowed':False,
            'findings':findings,'major_count':sum(f['severity']=='major' for f in findings),
            'limitations':'Read-only risk heuristics; no correction, approval, adjudication, or scientific truth guarantee.'}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--verification-dir',type=Path,required=True)
    p.add_argument('--review-dir',type=Path,required=True)
    p.add_argument('--out-dir',type=Path,required=True)
    args=p.parse_args()
    draft_path=args.verification_dir/'assessment-draft.json'
    review_path=args.review_dir/'review-report.json'
    out=args.out_dir.resolve()
    if any(out==x.resolve() or out.is_relative_to(x.resolve()) for x in (args.verification_dir,args.review_dir)):
        p.error('Output directory must be independent from both original runs')
    raw=draft_path.read_bytes(); draft=json.loads(raw); report=json.loads(review_path.read_bytes())
    if digest(raw)!=report.get('draft_file_sha256'):
        p.error('Review report is not bound to this exact draft; refusing to reconcile')
    result=check(draft,report)
    result['draft_sha256']=digest(raw);result['review_report_sha256']=digest(review_path.read_bytes())
    out.mkdir(parents=True,exist_ok=True)
    file=out/'reconciliation.json'
    content=json.dumps(result,ensure_ascii=False,indent=2)+'\n'
    if file.exists() and file.read_text()!=content:
        p.error('Existing report differs; use a NEW output directory')
    file.write_text(content)
    print('CLAIM:',result['claim_id']);print('STATUS:',result['status']);print('MAJOR:',result['major_count']);print('FINDINGS:',len(result['findings']))
    for f in result['findings']:print(' -',f['severity'],f['code'],f.get('criterion_id',f.get('source_id','')))
    print('REPORT:',file)

if __name__=='__main__': main()
