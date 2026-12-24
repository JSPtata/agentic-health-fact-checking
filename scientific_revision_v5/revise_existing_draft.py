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
    write_bytes_once(path, raw)


def write_bytes_once(path: Path, raw: bytes):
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


def video_inputs(root, claim_id):
    from revise_saved_assessment import load_inputs
    from verification_schemas import assessment_hash

    _, _, draft, provenance, review, _, paths = load_inputs(
        root, claim_id, review_decisions=('revise', 'needs_more_evidence'),
    )
    if review.get('extraction_faithful') is not True:
        raise ValueError('Resolve claim extraction before revising the evidence assessment')
    verification = paths[-2].parent
    saved_draft, draft_bytes = read_json(verification/'assessment-draft.json')
    if (saved_draft != draft or provenance['assessment_sha256'] != assessment_hash(draft)
            or provenance['snapshot_sha256'] != digest(paths[3].read_bytes())):
        raise ValueError('Video verification provenance does not bind this draft and screening snapshot')
    full_selection, selection_bytes = read_json(verification/'source-selection.json')
    selection = {
        **full_selection,
        'sources': [s for s in full_selection['sources']
                    if s['verification_scope'] == 'selected_complete_abstract'],
    }
    # The video review supplies criterion-level rationales only. The adapter
    # identifies the sources without attributing a source-level judgment to it.
    reviewer = {
        'draft_file_sha256': digest(draft_bytes),
        'status': 'requires_human_scientific_review',
        'adjudication_allowed': False,
        'independent_expert_review': False,
        'reviewer_findings': {
            'criterion_reviews': [
                {'criterion_id': row['criterion_id'], 'rationale': row['rationale'],
                 'finding': 'video_review_rationale'} for row in review['criterion_reviews']
            ],
            'source_reviews': [{'source_id': sid, 'rationale': 'No source-specific review was supplied.'}
                               for sid in draft['sources']],
            'review_summary': review['summary'],
            'unresolved_objections': review['unresolved_objections'],
        },
    }
    trace = {
        'run': str(root), 'review_decision': review['decision'],
        'review_response_sha256': digest(json.dumps(review, sort_keys=True).encode()),
        'original_selection_sha256': digest(selection_bytes),
    }
    return verification, draft, draft_bytes, selection, selection_bytes, reviewer, trace


def run(args):
    output=args.out_dir.expanduser().resolve()
    if args.from_run:
        protected_inputs = (args.from_run.expanduser().resolve(),)
    else:
        source_dir = args.verification_dir.expanduser().resolve()
        review_dir = args.review_dir.expanduser().resolve()
        protected_inputs = (source_dir, review_dir)
    for protected in protected_inputs:
        if (output==protected or output.is_relative_to(protected)
                or protected.is_relative_to(output)):
            raise ValueError('Output must be separate from BOTH original input directories')
    if args.replay_run and args.offline_response:
        raise ValueError('Choose --replay-run OR --offline-response, not both')
    if args.correction_file and not args.replay_run:
        raise ValueError('--correction-file requires --replay-run')
    if output.exists() and any(output.iterdir()) and not args.dry_run:
        raise ValueError('Output directory is nonempty: use a new one to preserve history')
    video_trace = None
    if args.from_run:
        source_dir, draft, db, selection, sb, reviewer, video_trace = video_inputs(
            protected_inputs[0], args.claim_id,
        )
        rb = json.dumps(reviewer, sort_keys=True).encode()
    else:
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
    review_binding_file = None if args.from_run else review_dir/'binding.json'
    if review_binding_file is not None and review_binding_file.is_file():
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
    if video_trace:
        prompt += '\nPrior review objections for assessment, which may be mistaken:\n' + json.dumps(
            reviewer['reviewer_findings']['unresolved_objections'], ensure_ascii=False,
        )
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

    # Replay the saved response from a FAILED local model run. Hash-match the
    # exact original source inputs and prompt before trusting a saved payload.
    # This does not fabricate a response or permit a bypass of adjudication.
    replay_metadata = None
    correction = None
    correction_metadata = None
    if args.replay_run:
        previous = args.replay_run.expanduser().resolve()
        if previous == output or previous.is_relative_to(output) or output.is_relative_to(previous):
            raise ValueError('Replay output must be separate from original model run')
        prior_binding, prior_binding_bytes = read_json(previous/'binding.json')
        prior_response, prior_response_bytes = read_json(previous/'revision-model-response.json')
        expected = {
            'source_draft_sha256': digest(db),
            'source_selection_sha256': digest(sb),
            'review_report_sha256': digest(rb),
            'prompt_sha256': digest(prompt.encode()),
            'schema_sha256': digest(json.dumps(schema,sort_keys=True).encode()),
        }
        for name, fingerprint in expected.items():
            if prior_binding.get(name) != fingerprint:
                raise ValueError('Replay binding mismatch: '+name)
        original_code = prior_binding.get('code_sha256') or {}
        expected_code = {
            'contracts.py':'ee98b994bc6be12d84d80ad2867d3ce8004b7897a56a9ae841034c0ead201a83',
            'revise_existing_draft.py':'5f37e1df2136801e416b749d4d41f0317cba71a8f276d75d556c56b4d7e38b75',
        }
        if video_trace:
            expected_code = {name: digest((HERE/name).read_bytes()) for name in expected_code}
            if prior_binding.get('video_review_provenance') != video_trace:
                raise ValueError('Replay does not match the saved video review')
        if original_code != expected_code:
            raise ValueError('Replay source code differs from the expected revision code')
        if (prior_binding.get('schema_version') != 'scientific-revision-binding-v5'
                or prior_binding.get('model') != args.model
                or not prior_binding.get('model_digest')):
            raise ValueError('Replay model identity missing or changed')
        observed = prior_response.get('prompt_eval_count')
        if (prior_response.get('done') is not True or prior_response.get('done_reason') != 'stop'
                or type(observed) is not int or observed <= 0
                or observed + output_cap + 512 > ctx):
            raise ValueError('Replay requires a complete, context-safe original model response')
        if not isinstance((prior_response.get('message') or {}).get('content'),str):
            raise ValueError('Replay model response missing content')
        replay_metadata = {'previous_binding_sha256':digest(prior_binding_bytes),
                           'previous_response_sha256':digest(prior_response_bytes),
                           'previous_run':str(previous)}
        if args.correction_file:
            correction_path = args.correction_file.expanduser().resolve()
            if correction_path.is_relative_to(output):
                raise ValueError('Keep the correction file separate from replay output')
            correction, correction_bytes = read_json(correction_path)
            if (not isinstance(correction, dict)
                    or set(correction) != {'original_response_sha256', 'author', 'reason', 'candidate'}
                    or correction['original_response_sha256'] != digest(prior_response_bytes)
                    or not isinstance(correction['candidate'], dict)
                    or not all(isinstance(correction[k], str) and correction[k].strip()
                               for k in ('author', 'reason'))):
                raise ValueError('Expected a correction with author, reason and the exact saved response hash')
            correction_metadata = {'file_sha256': digest(correction_bytes),
                                   'author': correction['author'], 'reason': correction['reason']}

    model_digest = (prior_binding['model_digest'] if args.replay_run else
                    'offline_test_response' if args.offline_response else identity(args.model))
    execution_mode = ('corrected_replay' if correction else
                      'validated_replay' if args.replay_run else
                      'offline_test_response' if args.offline_response else 'new_model_call')
    binding={
        'schema_version':'scientific-revision-binding-v5',
        'source_draft_sha256':digest(db),
        'source_selection_sha256':digest(sb),
        'review_report_sha256':digest(rb),
        'code_sha256':{name:digest((HERE/name).read_bytes()) for name in
                       ('contracts.py','revise_existing_draft.py')},
        'model':args.model if not args.offline_response else None,
        'model_digest':model_digest,
        'execution_mode':execution_mode,
        'replay_provenance':replay_metadata,
        'correction_provenance':correction_metadata,
        'prompt_sha256':digest(prompt.encode()),
        'schema_sha256':digest(json.dumps(schema,sort_keys=True).encode()),
        'reviewer_defects':defects,
        'research_status':'unapproved',
    }
    if video_trace:
        binding['video_review_provenance'] = video_trace
    output.mkdir(parents=True,exist_ok=True)
    write_once(output/'binding.json',binding)

    try:
        if args.replay_run:
            raw=prior_response
        elif args.offline_response:
            candidate,_=read_json(args.offline_response)
            raw={'done':True,'done_reason':'stop','message':{'content':json.dumps(candidate)},
                 'source':'offline_test_response','prompt_eval_count':None}
        else:
            raw=llm_call(prompt,schema,args.model,ctx,output_cap)
        if args.replay_run:
            write_bytes_once(output/'revision-model-response.json', prior_response_bytes)
        else:
            write_once(output/'revision-model-response.json',raw)
        if correction:
            write_bytes_once(output/'replay-correction.json', correction_bytes)
        print('GENERATION:',{k:raw.get(k) for k in ('done_reason','prompt_eval_count','eval_count')})
        if raw.get('done') is not True or raw.get('done_reason')!='stop':
            raise ValueError('Incomplete model generation; no draft saved')
        if not args.offline_response:
            used=raw.get('prompt_eval_count')
            if type(used) is not int or used<1 or used+output_cap+512>ctx:
                raise ValueError('Missing/unsafe observed input tokens; no draft saved')
        candidate = correction['candidate'] if correction else json.loads(raw['message']['content'])
        revised,ledger,plan,deltas=decode_revision(candidate,draft,refs)
        if correction:
            revised['review']['reviewer'] = 'v5-corrected-replay-unapproved'
            ledger['scope'] = 'Source appraisals from a separately documented correction. Requires scientific review.'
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
            'execution_mode':execution_mode,
            'correction_provenance':correction_metadata,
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
    inputs = p.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--verification-dir',type=Path)
    inputs.add_argument('--from-run',type=Path,help='Video run with a saved critical review')
    p.add_argument('--review-dir',type=Path)
    p.add_argument('--claim-id',help='Exact saved claim ID, required with --from-run')
    p.add_argument('--out-dir',type=Path,required=True)
    p.add_argument('--model',default='qwen3:4b')
    p.add_argument('--num-ctx',type=int,default=12288)
    p.add_argument('--output-tokens',type=int,default=3072)
    p.add_argument('--dry-run',action='store_true')
    p.add_argument('--offline-response',type=Path,help='Development fixture: never marks review complete')
    p.add_argument('--replay-run',type=Path,help='Reuse original completed Ollama response from a failed v5 run with input and model provenance checks; no model call')
    p.add_argument('--correction-file', type=Path,
                   help='Use a documented replacement candidate bound to the saved response; requires --replay-run')
    args=p.parse_args()
    if args.from_run:
        if not args.claim_id or args.review_dir:
            p.error('--from-run requires --claim-id and does not take --review-dir')
    elif not args.review_dir or args.claim_id:
        p.error('--verification-dir requires --review-dir and does not take --claim-id')
    if args.num_ctx<4096 or args.output_tokens<1024 or args.output_tokens>=args.num_ctx:
        p.error('Unsafe context/output budget')
    try:
        return run(args)
    except (OSError,ValueError,KeyError,TypeError,json.JSONDecodeError) as err:
        p.error(str(err))

if __name__=='__main__':
    raise SystemExit(main())
