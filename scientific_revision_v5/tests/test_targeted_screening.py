import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from screen_evidence_gaps import compile_report, load_round, review_packet
from verification_schemas import sha


def encode(value):
    return json.dumps(value).encode()


class TargetedScreeningTests(unittest.TestCase):
    def setUp(self):
        abstract = "Synthetic source for screening contract tests."
        self.source = {
            "pmid": "1", "title": "Synthetic abstract", "kind": "pubmed_abstract",
            "abstract": abstract, "abstract_sha256": sha(abstract.encode()),
            "abstract_available": True,
        }
        self.target = {
            "criterion_id": "C2", "criterion_wording": "Assess time since waking",
            "gap_type": "timing", "gap": "Timing-specific vascular outcome",
        }
        self.evidence = {
            "claims": [{
                "claim_id": "test-claim", "claim_text": "Stretch after waking to improve circulation.",
                "exposure": "Stretch", "outcome": "improve circulation", "context": "after waking",
                "evidence": [self.source],
            }],
            "searches": [{"returned_pmids": ["1", "2"], "targets": [self.target]}],
        }
        self.assessment = {
            "exposure": {"match": "match", "quote_ids": ["Q1"]},
            "outcome": {"match": "match", "quote_ids": ["Q1"]},
            "context": {"match": "partial", "quote_ids": ["Q1"]},
            "needs_scope_clarification": False,
            "reason": "Synthetic example of related evidence.",
            "gaps": ["Timing relative to waking is not reported."],
        }
        self.notes = {
            "evidence_sha256": sha(encode(self.evidence)),
            "reviewer": "Test fixture reviewer", "method": "assisted",
            "decisions": [{"criterion_id": "C2", "pmid": "1", "assessment": self.assessment}],
        }

    def compile(self):
        evidence = encode(self.evidence)
        return compile_report(evidence, encode(self.notes), load_round(evidence))

    def test_partial_match_keeps_the_criterion_open(self):
        report = self.compile()
        self.assertEqual(report["status"], "no_reverification_candidates")
        self.assertFalse(report["adjudication_allowed"])
        row, = report["criteria"]
        self.assertEqual(row["next_action"], "keep_criterion_unresolved_and_review_search_coverage")
        self.assertEqual(row["returned_pmids_outside_candidate_snapshot"], ["2"])
        screen, = row["screens"]
        self.assertEqual(screen["label"], "partial_match")
        self.assertEqual(screen["quotations"]["Q1"], self.source["abstract"])
        packet = review_packet(encode(self.evidence), load_round(encode(self.evidence)))
        self.assertEqual(packet["notes_template"]["evidence_sha256"], report["evidence_sha256"])

    def test_matching_candidate_is_routed_to_appraisal_but_has_no_verdict(self):
        self.assessment["context"]["match"] = "match"
        report = self.compile()
        self.assertEqual(report["status"], "reverification_candidates_available")
        self.assertFalse(report["adjudication_allowed"])
        row, = report["criteria"]
        self.assertEqual(row["reverification_candidate_pmids"], ["1"])
        self.assertEqual(row["next_action"], "appraise_candidates_alongside_prior_evidence")

    def test_stale_abstract_and_stale_notes_are_rejected(self):
        self.source["abstract"] += " A change."
        with self.assertRaisesRegex(ValueError, "Invalid PubMed abstract or hash"):
            self.compile()
        self.source["abstract_sha256"] = sha(self.source["abstract"].encode())
        with self.assertRaisesRegex(ValueError, "exact retrieval evidence file"):
            self.compile()

    def test_missing_duplicate_and_invented_quote_are_rejected(self):
        row = self.notes["decisions"].pop()
        with self.assertRaisesRegex(ValueError, "Missing screening decisions"):
            self.compile()
        self.notes["decisions"] = [row, copy.deepcopy(row)]
        with self.assertRaisesRegex(ValueError, "Unexpected or duplicate"):
            self.compile()
        self.notes["decisions"].pop()
        self.assessment["context"]["quote_ids"] = ["Q99"]
        with self.assertRaisesRegex(ValueError, "Unknown quotation ID"):
            self.compile()

    def test_empty_abstract_distinguished_from_screened_out(self):
        self.source.update(abstract="", abstract_sha256=sha(b""), abstract_available=False)
        self.notes.update(evidence_sha256=sha(encode(self.evidence)), decisions=[])
        report = self.compile()
        row, = report["criteria"]
        self.assertEqual(row["next_action"], "review_source_availability_or_scope")
        self.assertEqual(row["screens"][0]["label"], "abstract_unavailable")

    def test_timing_must_be_screened_even_if_extractor_context_is_empty(self):
        self.evidence["claims"][0]["context"] = None
        self.notes["evidence_sha256"] = sha(encode(self.evidence))
        self.assessment["context"] = {"match": "not_applicable", "quote_ids": []}
        with self.assertRaisesRegex(ValueError, "must evaluate the timing gap"):
            self.compile()
