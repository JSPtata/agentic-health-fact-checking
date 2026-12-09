#!/usr/bin/env python3
"""Evidence-aware revision of an existing UNAPPROVED health-claim draft.

Takes previous verifier and model-review artifacts, proposes source-level evidence
ledger, revised claim criteria and targeted retrieval intents. Never emits an
approved assessment, never adjudicates, never rewrites an earlier result.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import urllib.request

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(HERE))
from contracts import (build_request, check_inputs, decode_revision, digest,
                       risk_flags)

# Force localhost only: absence/presence of a paid API key must not matter.
os.environ['HEALTH_MODEL_BACKEND'] = 'ollama'
os.environ.pop('GEMINI_API_KEY', None)


def read_json(path: Path):
    raw=path.read_bytes()
    return json.loads(raw), raw


def write_once(path: Path, value):
    raw=(json.dumps(value,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode()
    if path.exists():
        if path.read_bytes()!=raw:
            raise ValueError('Refusing to overwrite different artifact: ' + str(path))
        return
    tmp=path.with_name('.'+path.name+'.tmp')
    if tmp.exists():
        raise ValueError('Stale temporary artifact: ' + str(tmp))
    tmp.write_bytes(raw)
    tmp.replace(path)


def identity(model):
    with urllib.request.urlopen('http://127.0.0.1:11434/api/tags',timeout=12) as stream:
        tags=json.load(stream)
    for row in tags.get('models',[]):
        if model in (row.get('name'),row.get('model')) and row.get('digest'):
            return row['digest']
    raise ValueError('Local Ollama model unavailable: '+model)


def llm_call(prompt, schema, model, ctx, output_cap):
    request_body={
        'model':model,'stream':False,'think':False,'format':schema,
        'messages':[{'role':'user','content':prompt}],
        'options':{'temperature':0,'num_ctx':ctx,'num_predict':output_cap},
    }
    request=urllib.request.Request('http://127.0.0.1:11434/api/chat',
       data=json.dumps(request_body,ensure_ascii=False).encode(),
       headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(request,timeout=360) as stream:
        raw=json.load(stream)
    return raw


def run(args):
    source_dir=args.verification_dir.expanduser().resolve()
    review_dir=args.review_dir.expanduser().resolve()
    output=args.out_dir.expanduser().resolve()
    for protected in (source_dir,review_dir):
        if (output==protected or output.is_relative_to(protected)
                or protected.is_relative_to(output)):
            raise ValueError('Output must be separate from BOTH original input directories')
    if output.exists() and any(output.iterdir()) and not args.dry_run:
        raise ValueError('Output directory is nonempty: use a new one to preserve history')
    draft,db=read_json(source_dir/'assessment-draft.json')
    selection,sb=read_json(source_dir/'source-selection.json')
    reviewer,rb=read_json(review_dir/'review-report.json')
    defects=check_inputs(draft,db,selection,reviewer)
    # Verify prior checkpoint hashes when present; never infer validity from a
    # matching filename or status alone.
    state_file=source_dir/'state.json'
    if state_file.is_file():
        state,_=read_json(state_file)
        recorded=state.get('output_hashes') or {}
        for name,raw in (('assessment-draft.json',db),('source-selection.json',sb)):
            if name in recorded and recorded[name]!=digest(raw):
                raise ValueError('Original verification checkpoint mismatch: '+name)
    review_binding_file=review_dir/'binding.json'
    if review_binding_file.is_file():
        review_binding,_=read_json(review_binding_file)
        if review_binding.get('verification_draft_file_sha256')!=digest(db):
            raise ValueError('Reviewer binding does not match original draft')
        if review_binding.get('selection_file_sha256')!=digest(sb):
            raise ValueError('Reviewer binding does not match source selection')
    try:
        from local_quote_backend import quote_anchors
        from verification_schemas import ReadyReport, assessment_hash
        from adjudicate_batch import decide
    except ImportError as err:
        raise ValueError('Install this kit INSIDE the original project root: '+str(err)) from err
    provenance_file=source_dir/'provenance.json'
    if provenance_file.is_file():
        provenance,_=read_json(provenance_file)
        if provenance.get('assessment_sha256') != assessment_hash(draft):
            raise ValueError('Verification provenance does not bind this exact assessment')
    prompt,schema,refs=build_request(draft,reviewer,quote_anchors)
    ctx=args.num_ctx
    output_cap=args.output_tokens
    total_bytes=len(prompt.encode())+len(json.dumps(schema,separators=(',',':')).encode())
    estimate=(total_bytes+2)//3+512
    print('CLAIM:',draft['claim']['claim_id'])
    print('SOURCE_ABSTRACTS:',len(draft['sources']),'| CRITERIA:',len(draft['criteria']))
    print('REVIEWER_INPUT_DEFECTS:',[d['code'] for d in defects])
    print('QUOTE_ANCHORS:',len(refs),'| ESTIMATED_INPUT_TOKENS:',estimate)
    print('NEXT_STAGE: source-grounded revision + conditional retrieval plan; no adjudication')
    print('BACKEND: local Ollama only; Gemini disabled')
    if estimate+output_cap+512>ctx:
        print('STATUS: context_budget_exceeded; refuse potentially partial evidence; no model call')
        return 3
    if args.dry_run:
        print('STATUS: dry_run_ok; original artifacts unchanged; no files or model calls')
        return 0

    model_digest='offline_test_response' if args.offline_response else identity(args.model)
    binding={
        'schema_version':'scientific-revision-binding-v5',
        'source_draft_sha256':digest(db),
        'source_selection_sha256':digest(sb),
        'review_report_sha256':digest(rb),
        'code_sha256':{name:digest((HERE/name).read_bytes()) for name in
                       ('contracts.py','revise_existing_draft.py')},
        'model':args.model if not args.offline_response else None,
        'model_digest':model_digest,
        'prompt_sha256':digest(prompt.encode()),
        'schema_sha256':digest(json.dumps(schema,sort_keys=True).encode()),
        'reviewer_defects':defects,
        'research_status':'unapproved',
    }
    output.mkdir(parents=True,exist_ok=True)
    write_once(output/'binding.json',binding)

    try:
        if args.offline_response:
            candidate,_=read_json(args.offline_response)
            raw={'done':True,'done_reason':'stop','message':{'content':json.dumps(candidate)},
                 'source':'offline_test_response','prompt_eval_count':None}
        else:
            raw=llm_call(prompt,schema,args.model,ctx,output_cap)
        write_once(output/'revision-model-response.json',raw)
        print('GENERATION:',{k:raw.get(k) for k in ('done_reason','prompt_eval_count','eval_count')})
        if raw.get('done') is not True or raw.get('done_reason')!='stop':
            raise ValueError('Incomplete model generation; no draft saved')
        if not args.offline_response:
            used=raw.get('prompt_eval_count')
            if type(used) is not int or used<1 or used+output_cap+512>ctx:
                raise ValueError('Missing/unsafe observed input tokens; no draft saved')
        candidate=json.loads(raw['message']['content'])
        revised,ledger,plan,deltas=decode_revision(candidate,draft,refs)
        revised['review']['assessment_sha256']=assessment_hash(revised)
        ReadyReport.model_validate(revised)
        from verification_schemas import sha
        result=decide(revised,sha(json.dumps(revised,sort_keys=True).encode()))
        if result.get('status')!='blocked' or result.get('verdict') is not None:
            raise ValueError('Adjudicator allowed an unapproved model revision')
        risks=risk_flags(revised,ledger)
        if any(r['severity']=='major' for r in risks):
            raise ValueError('Revised draft fails scientific risk gate: '+
                             ', '.join(r['code'] for r in risks))
        ledger['claim_id']=draft['claim']['claim_id']
        ledger['original_draft_sha256']=digest(db)
        plan['claim_id']=draft['claim']['claim_id']
        plan['source_coverage']=len(draft['sources'])
        summary={
            'schema_version':'scientific-revision-audit-v5',
            'status':'candidate_requires_new_review',
            'adjudication_allowed':False,
            'claim_id':draft['claim']['claim_id'],
            'input_reviewer_defects':defects,
            'scientific_warnings':risks,
            'original_draft_sha256':digest(db),
            'review_report_sha256':digest(rb),
            'revised_assessment_sha256':revised['review']['assessment_sha256'],
            'criterion_changes':deltas,
            'next_action':plan['next_action'],
            'limitations':'Quotation identity checks do not establish citation entailment or clinical truth. Model revisions require independent review.',
        }
        write_once(output/'assessment-draft.json',revised)
        write_once(output/'source-selection.json',selection)
        write_once(output/'evidence-ledger.json',ledger)
        write_once(output/'retrieval-plan.json',plan)
        write_once(output/'revision-audit.json',summary)
        print('STATUS: candidate_requires_new_review; adjudication blocked')
        print('CRITERIA_CHANGED:',len(deltas),'| RISK_WARNINGS:',len(risks))
        print('PROPOSED_NEXT_ACTION:',plan['next_action'])
        print('REVISION_DIR:',output)
        return 0
    except (OSError,ValueError,KeyError,TypeError,IndexError,json.JSONDecodeError) as err:
        write_once(output/'revision-failure.json',{
            'status':'revision_failed_closed','reason':str(err),
            'original_draft_sha256':digest(db),
            'adjudication_allowed':False,
        })
        print('STATUS: revision_failed_closed; existing results intact')
        print('ERROR:',err)
        return 2


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--verification-dir',type=Path,required=True)
    p.add_argument('--review-dir',type=Path,required=True)
    p.add_argument('--out-dir',type=Path,required=True)
    p.add_argument('--model',default='qwen3:4b')
    p.add_argument('--num-ctx',type=int,default=12288)
    p.add_argument('--output-tokens',type=int,default=3072)
    p.add_argument('--dry-run',action='store_true')
    p.add_argument('--offline-response',type=Path,help='Development fixture: never marks review complete')
    args=p.parse_args()
    if args.num_ctx<4096 or args.output_tokens<1024 or args.output_tokens>=args.num_ctx:
        p.error('Unsafe context/output budget')
    try:
        return run(args)
    except (OSError,ValueError,KeyError,TypeError,json.JSONDecodeError) as err:
        p.error(str(err))

if __name__=='__main__':
    raise SystemExit(main())
