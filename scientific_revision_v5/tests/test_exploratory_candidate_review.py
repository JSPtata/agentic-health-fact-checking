"""Saved query and abstract provenance checks for exploratory screening."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from review_exploratory_candidates import build_review, markdown, sha256


class ExploratoryCandidateReviewTests(unittest.TestCase):
    def setUp(self):
        abstract = "The apple was processed by osmotic dehydration."
        self.snapshot = {
            "profile": "exploratory-outcome-retrieval-v1",
            "claim": {"claim_id": "test-c001", "claim_text": "The diet causes body dryness."},
            "candidates": [{"pmid": "1", "title": "Food processing", "abstract": abstract,
                            "abstract_sha256": sha256(abstract.encode())}],
            "searches": [
                {"query": "first", "interpretation": "Whole-body hydration", "exposure": "The diet",
                 "ambiguous_phrase": "body dryness", "total_matches": "2",
                 "returned_pmids": ["1", "2"], "usable_pmids": ["1"]},
                {"query": "second", "interpretation": "Skin dryness", "exposure": "The diet",
                 "ambiguous_phrase": "body dryness", "total_matches": "1",
                 "returned_pmids": ["1"], "usable_pmids": ["1"]},
            ],
        }
        self.notes = {
            "profile": "exploratory-screening-notes-v1", "claim_id": "test-c001",
            "reviews": [{"query": "first", "pmid": "1", "disposition": "excluded",
                         "reason": "The apple was the measured subject.", "quote": "osmotic dehydration"}],
        }

    def review(self):
        return build_review(json.dumps(self.snapshot).encode(), json.dumps(self.notes).encode())

    def test_disposition_is_bound_to_each_query_and_keeps_claim_pending(self):
        report = self.review()
        self.assertEqual(report["status"], "claim_clarification_required")
        self.assertIsNone(report["verdict"])
        self.assertEqual(report["searches"][0]["disposition_counts"],
                         {"excluded": 1, "abstract_unavailable": 1})
        self.assertEqual(report["searches"][1]["disposition_counts"], {"unreviewed": 1})
        rendered = markdown(report)
        self.assertIn("**Excluded**", rendered)
        self.assertIn("**Awaiting review**", rendered)

    def test_rejects_mismatched_abstract_and_duplicate_notes(self):
        note = self.notes["reviews"][0]
        note["quote"] = "Whole-body hydration increased."
        with self.assertRaisesRegex(ValueError, "Review quote"):
            self.review()
        note["quote"] = "osmotic dehydration"
        self.notes["reviews"].append(note.copy())
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.review()

    def test_detects_modified_abstract(self):
        self.snapshot["candidates"][0]["abstract"] += " New material."
        with self.assertRaisesRegex(ValueError, "Abstract hash mismatch"):
            self.review()
