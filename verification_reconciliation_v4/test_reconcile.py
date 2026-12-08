import unittest
from reconcile import check

class Tests(unittest.TestCase):
    def test_cited_blood_flow_must_be_acknowledged(self):
        draft={'claim':{'claim_id':'c1','claim_text':'Always stretch after waking to boost circulation'},
               'sources':{'PMID:1':{'text':'Stretching improved femoral blood flow.'}},
               'criteria':[{'criterion_id':'C1','role':'core','wording':'exact claim','rationale':'Only blood glucose studied.',
                            'citations':[{'source_id':'PMID:1','quote':'Stretching improved femoral blood flow.'}]}]}
        review={'draft_file_sha256':'x','flagged_criterion_ids':['C1'],
                'reviewer_findings':{'overall_concern':'no_material_concerns_detected','criterion_reviews':[{'criterion_id':'C1','finding':'timing_or_context_mismatch','rationale':'Timing was not studied.'}], 'source_reviews':[],'review_summary':'Missing morning context.'}}
        result=check(draft,review);codes={f['code'] for f in result['findings']}
        self.assertIn('CORE_OMITS_CITED_FLOW_FINDING',codes)
        self.assertIn('OVERALL_CONCERN_CONTRADICTION',codes)
        self.assertFalse(result['adjudication_allowed'])
    def test_reviewer_coverage(self):
        d={'claim':{'claim_id':'x','claim_text':'x'},'sources':{},'criteria':[{'criterion_id':'C1','role':'core','rationale':'Fine.','citations':[]}]}
        r={'draft_file_sha256':'x','flagged_criterion_ids':[],'reviewer_findings':{'overall_concern':'uncertain','criterion_reviews':[], 'source_reviews':[]}}
        self.assertIn('REVIEW_COVERAGE_MISMATCH',{f['code'] for f in check(d,r)['findings']})

if __name__=='__main__':unittest.main()
