#!/usr/bin/env python3
"""Offline contract tests for quality v3. No model calls or project mutation."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, HERE / path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod

patcher = load('quality_apply', 'apply_upgrade.py')
gate = load('quality_gate', 'quality_gate.py')
reviewer = load('quality_review', 'review_existing_draft.py')

class QualityTests(unittest.TestCase):
    def setUp(self):
        claim = 'Always stretch your body after waking up to boost circulation.'
        text = ('OBJECTIVE: To assess stretching. RESULTS: Passive stretching improves '
                'femoral blood flow by 30% in a restricted group. '
                'The study does not report stretching on waking.')
        src = {'text':text, 'text_sha256':gate.sha(text.encode())}
        self.draft = {
            'schema_version':'adjudication-ready-v1',
            'claim':{'claim_id':'fitness-02-c001','claim_text':claim},
            'workflow_status':'incomplete','proposed_verdict':None,
            'sources':{'PMID:41666573':src},
            'criteria':[
                {'criterion_id':'C1','role':'core','wording':'Assess complete claim: '+claim,
                 'conclusion':'insufficient_evidence','applicability':'indirect',
                 'evidence_strength':'limited',
                 'rationale':'No evidence that stretching boosts circulation in any context.',
                 'citations':[{'source_id':'PMID:41666573','quote':'RESULTS: Passive stretching improves femoral blood flow by 30% in a restricted group.'}]},
                {'criterion_id':'C2','role':'qualifier','wording':'Assess event timing: after waking up',
                 'conclusion':'insufficient_evidence','applicability':'unclear',
                 'evidence_strength':'limited', 'rationale':'Timing was not examined in this study.',
                 'citations':[]},
                {'criterion_id':'C3','role':'qualifier','wording':'Assess generality: Always',
                 'conclusion':'insufficient_evidence','applicability':'indirect',
                 'evidence_strength':'limited', 'rationale':'A restricted study cannot establish universal benefit.',
                 'citations':[]},
            ],
            'summary':'No evidence that stretching improves circulation. (35 words)',
            'evidence_gaps':['No evidence for circulation.'],
            'review':{'decision':'revise','method':'model','claim_requirements_complete':False},
        }

    def test_prompt_patch_idempotent_and_citation_gate(self):
        synthetic = (
            '# Compact biomedical appraisal v3\n'
            '# Evidence coverage v2\n'
            'def bounded_request():\n'
            + patcher.OLD
            + '    priority = _evidence_priority\n'
            + 'def decode_bounded():\n'
            + '    for raw in []:\n'
            + '        item = dict(raw)\n'
            + '        requirement = requirements[item.pop("requirement_id")]\n'
        )
        revised = patcher.patch(synthetic)
        self.assertIn(patcher.MARKER, revised)
        self.assertIn('Evidence-bearing criterion is missing', revised)
        self.assertEqual(revised, patcher.patch(revised))

    def test_patch_fails_closed_on_unknown_source(self):
        with self.assertRaises(ValueError):
            patcher.patch('def x():\n    pass\n')

    def test_warns_overbroad_negative_evidence_and_wordcount(self):
        issues = gate.inspect(self.draft)['issues']
        codes = {x['code'] for x in issues}
        self.assertIn('POSSIBLE_OUTCOME_NEGATION', codes)
        self.assertIn('PARTIAL_EVIDENCE_NEEDS_ACKNOWLEDGMENT', codes)
        self.assertIn('META_SUMMARY', codes)

    def test_direct_timing_requires_evidence(self):
        self.draft['criteria'][1]['applicability'] = 'direct'
        self.draft['sources']['PMID:41666573']['text'] = ('RESULTS: Passive stretching improves blood flow.')
        self.draft['sources']['PMID:41666573']['text_sha256'] = gate.sha(self.draft['sources']['PMID:41666573']['text'].encode())
        self.assertIn('TIMING_DIRECTNESS_CONFLICT',
                      {x['code'] for x in gate.inspect(self.draft)['issues']})

    def test_missing_timing_and_bad_quote(self):
        self.draft['criteria'].pop(1)
        self.draft['criteria'][0]['citations'][0]['quote'] = 'Never appears.'
        codes = {x['code'] for x in gate.inspect(self.draft)['issues']}
        self.assertTrue({'MISSING_EVENT_QUALIFIER','UNTRACEABLE_QUOTE'} <= codes)

    def test_draft_not_modified(self):
        before = json.dumps(self.draft, sort_keys=True)
        gate.inspect(self.draft)
        self.assertEqual(before,json.dumps(self.draft, sort_keys=True))

    def test_source_selection_mismatch(self):
        selection={'sources':[{'verification_scope':'selected_complete_abstract'},
                              {'verification_scope':'not_assessed_in_this_draft'}]}
        codes = {x['code'] for x in gate.inspect(self.draft, selection)['issues']}
        self.assertIn('INCOMPLETE_SNAPSHOT_COVERAGE', codes)

    def test_review_prompt_grounded_and_anchored(self):
        local = types.ModuleType('local_quote_backend')
        local.quote_anchors = lambda text: {'Q1':text}
        prior = sys.modules.get('local_quote_backend')
        sys.modules['local_quote_backend'] = local
        try:
            prompt,schema,refs,source_ids,criterion_ids = reviewer.build_review_request(self.draft)
            self.assertEqual(len(refs),1)
            self.assertEqual(len(source_ids),1)
            self.assertEqual(len(criterion_ids),3)
            self.assertIn('independently',prompt.casefold())
            self.assertIn('femoral blood flow',prompt)
            self.assertIn('additionalProperties',json.dumps(schema))
        finally:
            if prior is None: sys.modules.pop('local_quote_backend',None)
            else: sys.modules['local_quote_backend']=prior

    def test_reviewer_rejects_wrong_source_quotes(self):
        refs={'D1-Q1':'PMID:1','D2-Q1':'PMID:2'}
        response={'source_reviews':[
                {'source_id':'PMID:1','evidence_type':'proposed_mechanism','exact_claim_fit':'partial','rationale':'Only proposed mechanism shown.','quote_ids':['D2-Q1']},
                {'source_id':'PMID:2','evidence_type':'measured_related_outcome','exact_claim_fit':'partial','rationale':'Related outcome measured in context.','quote_ids':['D2-Q1']},
            ],'criterion_reviews':[
                {'criterion_id':'C1','finding':'understates_evidence','rationale':'Contradicts cited abstract blood flow observation.','quote_ids':['D1-Q1']},
            ],'overall_concern':'material_concerns','review_summary':'Needs correction'}
        with self.assertRaisesRegex(ValueError,'fabricated or from another article'):
            reviewer.validate_review(response,refs,['PMID:1','PMID:2'],['C1'])

    def test_reviewer_requires_all_claim_criteria(self):
        refs={'D1-Q1':'PMID:1'}
        response={'source_reviews':[{'source_id':'PMID:1','evidence_type':'measured_related_outcome','exact_claim_fit':'partial',
                                     'rationale':'A restricted effect was measured.','quote_ids':['D1-Q1']}],
                  'criterion_reviews':[], 'overall_concern':'uncertain','review_summary':'More review required'}
        with self.assertRaisesRegex(ValueError,'every claim requirement'):
            reviewer.validate_review(response,refs,['PMID:1'],['C1'])

    def test_hash_tampering_fails_before_model_call(self):
        self.draft['sources']['PMID:41666573']['text_sha256']='0'*64
        local = types.ModuleType('local_quote_backend')
        local.quote_anchors = lambda text: {'Q1':text}
        prior = sys.modules.get('local_quote_backend')
        sys.modules['local_quote_backend'] = local
        try:
            with self.assertRaisesRegex(ValueError,'hash mismatch'):
                reviewer.build_review_request(self.draft)
        finally:
            if prior is None: sys.modules.pop('local_quote_backend',None)
            else: sys.modules['local_quote_backend']=prior

if __name__ == '__main__':
    unittest.main(verbosity=2)
