"""Offline, synthetic tests. No network, Ollama, paid APIs, or user-file writes."""
from __future__ import annotations
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
import tempfile
import subprocess
import shutil

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from contracts import build_request, check_inputs, decode_revision, digest, risk_flags


def fixture():
    claim='Always stretch your body after waking up to boost circulation.'
    abstracts={
        'PMID:38028788': ('RESULTS: Stretching during 14 weeks was associated with lower systolic blood pressure in older inactive women. '
                          'Morning timing and blood flow were not measured in this study.'),
        'PMID:38918221': ('RESULTS: A review of stretching for sleep-disordered patients found limited improvements in some sleep outcomes. '
                          'Better circulation was suggested as a possible mechanism rather than measured.'),
        'PMID:41666573': ('RESULTS: Passive stretching for 40 minutes reduced blood glucose and the review reports chronic improvement '
                          'in femoral blood flow by 30% and flow-mediated dilation by 25% in restricted populations.'),
    }
    sources={sid:{'text':text,'text_sha256':digest(text.encode())} for sid,text in abstracts.items()}
    criteria=[
        {'criterion_id':'C1','wording':'Assess complete claim: '+claim, 'role':'core',
         'conclusion':'insufficient_evidence','applicability':'indirect','evidence_strength':'limited',
         'rationale':'The paper reports glucose reduction but not morning timing.',
         'citations':[{'source_id':'PMID:41666573','quote':abstracts['PMID:41666573']}]},
        {'criterion_id':'C2','wording':'Assess event timing: after waking up','role':'qualifier',
         'conclusion':'insufficient_evidence','applicability':'indirect','evidence_strength':'limited',
         'rationale':'No abstract reports stretching specifically upon waking.',
         'citations':[{'source_id':'PMID:38028788','quote':abstracts['PMID:38028788']}]},
        {'criterion_id':'C3','wording':'Assess generality: Always','role':'qualifier',
         'conclusion':'insufficient_evidence','applicability':'indirect','evidence_strength':'limited',
         'rationale':'Restricted study groups do not establish a universal recommendation.',
         'citations':[{'source_id':'PMID:38918221','quote':abstracts['PMID:38918221']}]},
    ]
    draft={'schema_version':'adjudication-ready-v1',
           'claim':{'claim_id':'fitness-02-c001','claim_text':claim},
           'workflow_status':'incomplete','proposed_verdict':None,
           'sources':sources,'criteria':criteria,'summary':'Previously drafted interpretation.',
           'evidence_gaps':['Bounded assessment of 3/3 available abstracts; no full-text appraisal.'],
           'review':{'decision':'revise','claim_requirements_complete':False}}
    raw=json.dumps(draft,indent=2).encode()
    selection={'sources':[{'pmid':sid.removeprefix('PMID:'),
                            'verification_scope':'selected_complete_abstract'} for sid in sources]}
    findings={'criterion_reviews':[
                 {'criterion_id':cid,'finding':'timing_or_context_mismatch','rationale':'Timing not addressed.'}
                 for cid in ('C1','C2','C3')],
              'source_reviews':[
                 {'source_id':sid,'rationale':'Preliminary analysis may be incomplete.'}
                 for sid in sources],
              'overall_concern':'no_material_concerns_detected',
              'review_summary':'The previous reviewer reported objections.'}
    reviewer={'status':'requires_human_scientific_review','adjudication_allowed':False,
              'independent_expert_review':False, 'draft_file_sha256':digest(raw),
              'reviewer_findings':findings}
    return draft,raw,selection,reviewer


def anchors(text):
    return {'Q1':text}


def candidate(draft):
    ids=sorted(draft['sources'])
    cards=[]
    for i,sid in enumerate(ids,1):
        relation=('proxy_measured' if sid=='PMID:38028788' else
                  'mechanism_proposed' if sid=='PMID:38918221' else 'target_measured')
        endpoint=('blood pressure' if sid=='PMID:38028788' else
                  'sleep quality' if sid=='PMID:38918221' else 'femoral blood flow')
        cards.append({'source_id':sid, 'outcome_relation':relation,'measured_endpoint':endpoint,
                      'reported_finding':'The paper reports a context-specific finding.',
                      'study_context':'Restricted study populations and exercise regimens.',
                      'timing':'No after-waking comparison was reported.',
                      'limitations':'The populations and interventions differ from the claim.',
                      'quote_ids':[f'D{i}-Q1']})
    criteria=[
        {'criterion_id':'C1','conclusion':'insufficient_evidence','applicability':'indirect',
         'evidence_strength':'limited','rationale':(
             'The review reports improved femoral blood flow in a specific stretching context, '
             'but it does not establish a benefit uniquely after waking or a universal recommendation.'),
         'quote_ids':['D3-Q1','D1-Q1']},
        {'criterion_id':'C2','conclusion':'insufficient_evidence','applicability':'indirect',
         'evidence_strength':'limited','rationale':(
             'The available abstracts did not examine stretching after waking as a timing-specific intervention.'),
         'quote_ids':['D1-Q1','D3-Q1']},
        {'criterion_id':'C3','conclusion':'insufficient_evidence','applicability':'indirect',
         'evidence_strength':'limited','rationale':(
             'The studied populations are restricted, so this evidence does not justify an always recommendation.'),
         'quote_ids':['D3-Q1']},
    ]
    return {'source_appraisals':cards,'criteria':criteria,
            'summary':('The literature contains a narrower report of improved femoral blood flow, '
                       'but does not establish post-waking timing or universal application.'),
            'evidence_gaps':['No supplied study directly compares stretching after waking with other times.'],
            'next_action':'targeted_retrieval',
            'targeted_gaps':[{'criterion_id':'C2','gap':'Evidence for post-waking timing.',
                              'query_intent':'stretching after waking morning timing blood flow trial'}]}

class V5ContractTests(unittest.TestCase):
    def setUp(self):
        self.draft,self.raw,self.selection,self.reviewer=fixture()
        self.before=json.dumps(self.draft,sort_keys=True)
        self.prompt,self.schema,self.refs=build_request(self.draft,self.reviewer,anchors)

    def test_strict_source_identity_3_of_3(self):
        defects=check_inputs(self.draft,self.raw,self.selection,self.reviewer)
        self.assertEqual([x['code'] for x in defects],['REVIEWER_SELF_CONTRADICTION'])
        self.assertEqual(len(self.refs),3)

    def test_rejects_incomplete_snapshot(self):
        self.selection['sources'][1]['verification_scope']='not_assessed_in_this_draft'
        with self.assertRaisesRegex(ValueError,'complete'):
            check_inputs(self.draft,self.raw,self.selection,self.reviewer)

    def test_rejects_source_tampering(self):
        self.draft['sources']['PMID:41666573']['text']+=' alter'
        with self.assertRaisesRegex(ValueError,'hash mismatch'):
            check_inputs(self.draft,self.raw,self.selection,self.reviewer)

    def test_rejects_stale_review(self):
        self.reviewer['draft_file_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'exact draft'):
            check_inputs(self.draft,self.raw,self.selection,self.reviewer)

    def test_rejects_original_approved_state(self):
        self.draft['workflow_status']='complete'
        with self.assertRaisesRegex(ValueError,'incomplete unapproved'):
            check_inputs(self.draft,self.raw,self.selection,self.reviewer)

    def test_request_contains_complete_source_text(self):
        for s in self.draft['sources'].values():
            self.assertIn(s['text'],self.prompt)
        self.assertIn('target_measured',json.dumps(self.schema))
        self.assertIn('targeted_retrieval',json.dumps(self.schema))

    def test_rejects_quote_id_fabrication(self):
        v=candidate(self.draft)
        v['criteria'][0]['quote_ids']=['D7-Q99']
        with self.assertRaisesRegex(ValueError,'Fabricated'):
            decode_revision(v,self.draft,self.refs)

    def test_rejects_cross_source_quote_in_source_card(self):
        v=candidate(self.draft)
        v['source_appraisals'][0]['quote_ids']=['D3-Q1']
        with self.assertRaisesRegex(ValueError,'wrong original abstract'):
            decode_revision(v,self.draft,self.refs)

    def test_rejects_changed_requirement_order(self):
        v=candidate(self.draft)
        v['criteria'].reverse()
        with self.assertRaisesRegex(ValueError,'order and IDs'):
            decode_revision(v,self.draft,self.refs)

    def test_rejects_truncated_rationale(self):
        v=candidate(self.draft)
        v['criteria'][0]['rationale']='The review reports improved femoral blood flow but not the'
        with self.assertRaisesRegex(ValueError,'possibly truncated'):
            decode_revision(v,self.draft,self.refs)

    def test_rejects_missing_retrieval_gap(self):
        v=candidate(self.draft);v['targeted_gaps']=[]
        with self.assertRaisesRegex(ValueError,'requires explicit'):
            decode_revision(v,self.draft,self.refs)

    def test_corrected_revision_is_unapproved_and_immutable(self):
        v=candidate(self.draft)
        draft,ledger,plan,delta=decode_revision(v,self.draft,self.refs)
        self.assertEqual(self.before,json.dumps(self.draft,sort_keys=True))
        self.assertEqual(draft['workflow_status'],'incomplete')
        self.assertEqual(draft['review']['decision'],'revise')
        self.assertIsNone(draft['review']['assessment_sha256'])
        self.assertIsNone(draft['proposed_verdict'])
        self.assertEqual(len(ledger['source_appraisals']),3)
        self.assertEqual(plan['next_action'],'targeted_retrieval')
        self.assertFalse(plan['adjudication_allowed'])
        self.assertEqual(risk_flags(draft,ledger),[])
        self.assertTrue(delta)

    def test_overbroad_negation_risk_is_blocking(self):
        v=candidate(self.draft)
        v['criteria'][0]['rationale']='There is no evidence for blood flow circulation under any conditions.'
        draft,ledger,plan,delta=decode_revision(v,self.draft,self.refs)
        codes={i['code'] for i in risk_flags(draft,ledger)}
        self.assertIn('BROAD_NEGATION_OF_REPORTED_OUTCOME',codes)

    def test_fails_on_missing_core_measured_result(self):
        v=candidate(self.draft)
        v['criteria'][0]['rationale']='The intervention does not examine timing or population in this context.'
        draft,ledger,plan,delta=decode_revision(v,self.draft,self.refs)
        self.assertIn('CORE_OMITS_CIRCULATION_OUTCOME',
                      {i['code'] for i in risk_flags(draft,ledger)})



class CLIIntegrationTests(unittest.TestCase):
    """Simulate a repo checkout; verify complete orchestration without Ollama."""
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.kit=self.root/'scientific_revision_v5'
        self.kit.mkdir()
        src=Path(__file__).resolve().parents[1]
        for name in ('contracts.py','revise_existing_draft.py'):
            shutil.copy2(src/name, self.kit/name)
        scripts=self.root/'scripts'
        scripts.mkdir()
        (scripts/'local_quote_backend.py').write_text('def quote_anchors(text): return {"Q1":text}\n')
        (scripts/'verification_schemas.py').write_text('''
import json, hashlib
sha=lambda data:hashlib.sha256(data).hexdigest()
def assessment_hash(value):
    x={k:v for k,v in value.items() if k!='review'}
    x.setdefault('proposed_verdict',None)
    return sha(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
class ReadyReport:
    @staticmethod
    def model_validate(value):
        if value['review']['decision']!='revise': raise ValueError('not unapproved')
        return value
''')
        (scripts/'adjudicate_batch.py').write_text('def decide(data,input_hash): return {"status":"blocked","verdict":None}\n')
        self.draft,self.raw,self.selection,self.reviewer=fixture()
        self.verification=self.root/'verification'
        self.review=self.root/'review'
        self.verification.mkdir();self.review.mkdir()
        (self.verification/'assessment-draft.json').write_bytes(self.raw)
        (self.verification/'source-selection.json').write_text(json.dumps(self.selection))
        (self.review/'review-report.json').write_text(json.dumps(self.reviewer))
        self.response=self.root/'candidate.json'
        self.response.write_text(json.dumps(candidate(self.draft)))
        self.output=self.root/'output'

    def cli(self,*extra):
        cmd=[sys.executable,str(self.kit/'revise_existing_draft.py'),
             '--verification-dir',str(self.verification),'--review-dir',str(self.review),
             '--out-dir',str(self.output),*extra]
        return subprocess.run(cmd,text=True,capture_output=True,timeout=12)

    def test_dry_run_never_creates_output(self):
        r=self.cli('--dry-run')
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertFalse(self.output.exists())
        self.assertIn('dry_run_ok',r.stdout)

    def test_offline_response_produces_unapproved_candidate(self):
        old=self.raw
        r=self.cli('--offline-response',str(self.response))
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        result=json.loads((self.output/'assessment-draft.json').read_text())
        self.assertEqual(result['workflow_status'],'incomplete')
        self.assertEqual(result['sources'],self.draft['sources'])
        self.assertEqual(result['review']['decision'],'revise')
        self.assertEqual(old,(self.verification/'assessment-draft.json').read_bytes())
        self.assertEqual(json.loads((self.output/'retrieval-plan.json').read_text())['next_action'],
                         'targeted_retrieval')
        self.assertFalse(json.loads((self.output/'revision-audit.json').read_text())['adjudication_allowed'])
        self.assertFalse(json.loads((self.output/'retrieval-plan.json').read_text())['adjudication_allowed'])

    def test_malformed_offline_response_fails_closed(self):
        bad=candidate(self.draft)
        bad['criteria'][0]['quote_ids']=['D9-Q17']
        self.response.write_text(json.dumps(bad))
        r=self.cli('--offline-response',str(self.response))
        self.assertEqual(r.returncode,2,r.stdout+r.stderr)
        self.assertFalse((self.output/'assessment-draft.json').exists())
        self.assertEqual(json.loads((self.output/'revision-failure.json').read_text())['status'],
                         'revision_failed_closed')

    def test_nonempty_directory_is_immutable(self):
        self.output.mkdir()
        (self.output/'keep.txt').write_text('do not touch')
        r=self.cli('--offline-response',str(self.response))
        self.assertNotEqual(r.returncode,0)
        self.assertEqual((self.output/'keep.txt').read_text(),'do not touch')


class PeriodlessAndReplayTests(unittest.TestCase):
    def setUp(self):
        self.draft,self.raw,self.selection,self.reviewer=fixture()
        self.prompt,self.schema,self.refs=build_request(self.draft,self.reviewer,anchors)

    def test_three_actual_periodless_source_findings_are_accepted(self):
        v=candidate(self.draft)
        texts={
            'PMID:38028788':'systolic and diastolic blood pressure improved in groups that trained (FT, MT, FTSAH, MTSAH) compared to control groups',
            'PMID:38918221':'Stretching exercises showed positive trends in sleep quality improvement (trivial to very large magnitudes) in individuals with sleep disorders',
            'PMID:41666573':'Passive stretching for 40 min acutely lowered blood glucose by 24-28 mg/dL, chronically improves femoral blood flow by 30% and flow-mediated dilation by 25%',
        }
        for c in v['source_appraisals']:
            c['reported_finding']=texts[c['source_id']]
        result,ledger,plan,delta=decode_revision(v,self.draft,self.refs)
        self.assertEqual(len(ledger['source_appraisals']),3)
        self.assertFalse(plan['adjudication_allowed'])
        self.assertEqual(result['workflow_status'],'incomplete')
        self.assertEqual(self.draft['criteria'][0]['rationale'],
                         'The paper reports glucose reduction but not morning timing.')

    def test_dangling_fragments_still_rejected(self):
        for ending in ('but not the','compared with','reported by','after the','post-wak'):
            v=candidate(self.draft)
            v['source_appraisals'][0]['reported_finding']='This study found changes in blood pressure '+ending
            with self.subTest(ending=ending),self.assertRaisesRegex(ValueError,'possibly truncated'):
                decode_revision(v,self.draft,self.refs)

    def test_flags_results_citation_timing_and_measured_flow_mismatches(self):
        pressure = 'BACKGROUND: The study examined blood pressure.'
        sleep = 'RESULTS: The review reports modest changes in sleep quality.'
        flow = 'RESULTS: The review reports improved femoral blood flow by 30%.'
        examples = [
            ('PMID:38028788', pressure + ' RESULTS: Blood pressure varied.', pressure,
             'Timing unspecified', 'proxy_measured'),
            ('PMID:38918221', sleep, sleep, 'Acute effects after 40 minutes', 'mechanism_proposed'),
            ('PMID:41666573', flow + ' The intervention lasted 40 min.', flow,
             'After 40 minutes', 'mechanism_proposed'),
        ]
        revised, ledger, _, _ = decode_revision(candidate(self.draft), self.draft, self.refs)
        for card, (source_id, text, quote, timing, relation) in zip(ledger['source_appraisals'], examples):
            self.assertEqual(card['source_id'], source_id)
            revised['sources'][source_id]['text'] = text
            card.update(timing=timing, outcome_relation=relation,
                        citations=[{'source_id':source_id, 'quote':quote}])

        issues = {(item['source_id'], item['code']) for item in risk_flags(revised, ledger)}
        self.assertEqual(issues, {
            ('PMID:38028788', 'RESULTS_CITATION_NEEDED'),
            ('PMID:38918221', 'DURATION_NOT_FOUND_IN_SOURCE'),
            ('PMID:41666573', 'QUANTIFIED_VASCULAR_RESULT_REQUIRES_CHECK'),
        })

class ReplayCLITests(CLIIntegrationTests):
    def setUp(self):
        super().setUp()
        from contracts import digest
        self.previous=self.root/'previous_failed_v5'
        self.previous.mkdir()
        prompt,schema,refs=build_request(self.draft,self.reviewer,anchors)
        binding={
            'schema_version':'scientific-revision-binding-v5',
            'source_draft_sha256':digest(self.raw),
            'source_selection_sha256':digest((self.verification/'source-selection.json').read_bytes()),
            'review_report_sha256':digest((self.review/'review-report.json').read_bytes()),
            'prompt_sha256':digest(prompt.encode()),
            'schema_sha256':digest(json.dumps(schema,sort_keys=True).encode()),
            'model':'qwen3:4b','model_digest':'sha-test-only',
            'code_sha256':{
              'contracts.py':'ee98b994bc6be12d84d80ad2867d3ce8004b7897a56a9ae841034c0ead201a83',
              'revise_existing_draft.py':'5f37e1df2136801e416b749d4d41f0317cba71a8f276d75d556c56b4d7e38b75',
            }
        }
        (self.previous/'binding.json').write_text(json.dumps(binding))
        value=candidate(self.draft)
        for card in value['source_appraisals']:
            card['reported_finding']='The paper reports a context-specific finding without a terminal period'
        response={'done':True,'done_reason':'stop','prompt_eval_count':3021,
                  'eval_count':1259,'message':{'content':json.dumps(value)}}
        (self.previous/'revision-model-response.json').write_text(json.dumps(response))

    def test_replay_saved_model_response_without_ollama(self):
        r=self.cli('--replay-run',str(self.previous))
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        self.assertIn('candidate_requires_new_review',r.stdout)
        self.assertFalse(json.loads((self.output/'revision-audit.json').read_text())['adjudication_allowed'])
        b=json.loads((self.output/'binding.json').read_text())
        self.assertEqual(b['execution_mode'],'validated_replay')
        self.assertEqual(b['model_digest'],'sha-test-only')
        self.assertEqual(b['replay_provenance']['previous_run'],str(self.previous.resolve()))

    def test_replay_refuses_changed_prompt_or_draft(self):
        prior=self.previous/'binding.json'
        b=json.loads(prior.read_text());b['source_draft_sha256']='0'*64
        prior.write_text(json.dumps(b))
        r=self.cli('--replay-run',str(self.previous))
        self.assertNotEqual(r.returncode,0)
        self.assertIn('Replay binding mismatch',r.stderr)
        self.assertFalse(self.output.exists())

    def test_replay_rejects_incomplete_generation(self):
        file=self.previous/'revision-model-response.json'
        value=json.loads(file.read_text());value['done_reason']='length'
        file.write_text(json.dumps(value))
        r=self.cli('--replay-run',str(self.previous))
        self.assertNotEqual(r.returncode,0)
        self.assertIn('complete, context-safe',r.stderr)
        self.assertFalse(self.output.exists())

    def test_corrected_replay_preserves_original_bytes_and_review_boundary(self):
        response = (self.previous/'revision-model-response.json').read_bytes()
        replacement = candidate(self.draft)
        replacement['summary'] = 'A separately documented source appraisal remains unapproved.'
        correction = self.root/'correction.json'
        correction.write_text(json.dumps({
            'author':'test source reviewer', 'reason':'Correct source interpretation.',
            'original_response_sha256':digest(response), 'candidate':replacement,
        }))
        result = self.cli('--replay-run',str(self.previous),'--correction-file',str(correction))
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual((self.output/'revision-model-response.json').read_bytes(),response)
        self.assertEqual((self.output/'replay-correction.json').read_bytes(),correction.read_bytes())
        draft = json.loads((self.output/'assessment-draft.json').read_bytes())
        self.assertEqual(draft['summary'],replacement['summary'])
        self.assertEqual(draft['review']['decision'],'revise')
        self.assertIsNone(draft['proposed_verdict'])
        audit = json.loads((self.output/'revision-audit.json').read_bytes())
        self.assertEqual(audit['execution_mode'],'corrected_replay')
        self.assertFalse(audit['adjudication_allowed'])

    def test_correction_bound_to_wrong_response_is_rejected(self):
        correction = self.root/'correction.json'
        correction.write_text(json.dumps({
            'author':'test source reviewer', 'reason':'Correct source interpretation.',
            'original_response_sha256':'0'*64, 'candidate':candidate(self.draft),
        }))
        result = self.cli('--replay-run',str(self.previous),'--correction-file',str(correction))
        self.assertNotEqual(result.returncode,0)
        self.assertIn('exact saved response hash',result.stderr)
        self.assertFalse(self.output.exists())

if __name__=='__main__':unittest.main(verbosity=2)
