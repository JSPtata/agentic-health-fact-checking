"""Regression checks for scoped magnitudes in bounded verification."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from prepare_assessment_draft import bounded_request, claim_requirements, decode_bounded
from verification_schemas import sha


class ClaimRequirementsTests(unittest.TestCase):
    def setUp(self):
        self.claim = {
            "claim_id": "diet-example",
            "claim_text": (
                "People eating a lot of processed foods who switch to a different diet "
                "lose a lot of fat very, very quickly."
            ),
            "context": "People eating a lot of processed foods",
            "exposure": "switch to a different diet",
            "outcome": "lose a lot of fat",
        }

    def test_same_modifier_has_two_distinct_grounded_requirements(self):
        rows = claim_requirements(self.claim)
        self.assertEqual([row["kind"] for row in rows], [
            "whole_claim", "context", "context_magnitude", "outcome_magnitude", "timing",
        ])
        self.assertEqual(rows[2]["source_quote"], "People eating a lot of processed foods")
        self.assertEqual(rows[3]["source_quote"], "lose a lot of fat")
        self.assertIn("magnitude of the claimed outcome", rows[3]["wording"])
        self.assertEqual(rows[4]["source_quote"], "very, very quickly")

    def test_intervention_amount_and_outcome_amount_stay_distinct(self):
        claim = {
            "claim_text": "Eating a lot of fruit makes people lose a lot of fat.",
            "exposure": "Eating a lot of fruit",
            "outcome": "lose a lot of fat",
        }
        self.assertEqual([row["kind"] for row in claim_requirements(claim)], [
            "whole_claim", "exposure_magnitude", "outcome_magnitude",
        ])

    def test_unscoped_amount_keeps_the_generic_requirement(self):
        claim = {"claim_text": "The intervention helped a lot."}
        _, amount = claim_requirements(claim)
        self.assertEqual(amount["kind"], "magnitude")
        self.assertEqual(amount["source_quote"], "a lot")

    def test_brisk_walking_requires_a_separate_pace_assessment(self):
        claim = {
            "claim_text": "Regular brisk walking lowers systolic blood pressure in adults with hypertension.",
            "context": "adults with hypertension",
        }
        rows = claim_requirements(claim)
        self.assertEqual([row["kind"] for row in rows], [
            "whole_claim", "context", "intervention_pace",
        ])
        self.assertEqual(rows[-1]["source_quote"], "brisk walking")
        claim["claim_text"] = claim["claim_text"].replace("brisk walking", "walking")
        self.assertEqual(len(claim_requirements(claim)), 2)

    def test_quote_uses_original_whitespace_and_capitalization(self):
        claim = {"claim_text": "They LOSE a lot of\nfat.", "outcome": "lose a lot of fat"}
        _, amount = claim_requirements(claim)
        self.assertEqual(amount["kind"], "outcome_magnitude")
        self.assertEqual(amount["source_quote"], "LOSE a lot of\nfat")

    def test_missing_outcome_amount_is_rejected_and_ids_follow_the_checklist(self):
        text = "Synthetic abstract: Both groups reduced fat mass at the final visit."
        card = {
            "source_id": "example",
            "source": {"text": text, "metadata": {
                "pmid": "123", "title": "Synthetic abstract", "abstract_sha256": sha(text.encode()),
            }},
        }
        prompt, schema, refs, groups = bounded_request(self.claim, [card], 1)
        self.assertEqual(schema["properties"]["criteria"]["minItems"], 5)
        self.assertIn("Limit all stated evidence gaps to the supplied abstracts", prompt)
        quotation = next(iter(refs))
        assessment = {
            "facts": {"D1": {
                "design": "Synthetic", "population": "Synthetic", "intervention_comparator": "Synthetic",
                "outcomes": "Fat mass", "results": "Both groups reduced fat mass.",
                "limitations": "Test fixture only.", "quote_ids": [quotation],
            }},
            "criteria": [
                {"requirement_id": f"R{index}", "conclusion": "insufficient_evidence",
                 "applicability": "indirect", "evidence_strength": "limited",
                 "rationale": "This is a synthetic fixture.", "quote_ids": [quotation]}
                for index in (5, 3, 1, 2)
            ],
            "summary": "Test fixture.", "evidence_gaps": [],
        }
        with self.assertRaisesRegex(ValueError, "every checklist requirement"):
            decode_bounded(assessment, self.claim, refs, groups, "Abstract-only fixture.")
        assessment["criteria"].append({**assessment["criteria"][0], "requirement_id": "R4"})
        draft, _ = decode_bounded(assessment, self.claim, refs, groups, "Abstract-only fixture.")
        outcome = draft["criteria"][3]
        self.assertEqual(outcome["criterion_id"], "C4")
        self.assertIn("lose a lot of fat", outcome["wording"])
        self.assertEqual(draft["workflow_status"], "incomplete")
        self.assertIsNone(draft["proposed_verdict"])
