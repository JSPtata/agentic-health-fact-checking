"""Check the bounded shortlist and the post-screen verification preference."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from prepare_assessment_draft import bounded_request, claim_requirements, decode_bounded
from select_screening_sources import reported_body_fat, screen_shortlist
from verification_schemas import sha


def job(pmid, rank, text):
    return {
        "source_id": "source-" + pmid,
        "source": {"text": text, "metadata": {
            "pmid": pmid, "title": "Test article " + pmid,
            "ranking_positions": {"cross_encoder": rank, "bi_encoder": rank},
        }},
    }


class SourceSelectionTests(unittest.TestCase):
    def setUp(self):
        self.claim = {
            "claim_id": "test", "claim_text": "The diet leads people to lose body fat.",
            "outcome": "lose body fat",
        }
        self.weight = job("1", 1, "RESULTS: There was significant weight loss after the intervention.")
        self.waist = job("2", 2, "RESULTS: The intervention reduced waist circumference.")
        self.fat = job("3", 9, "RESULTS: Both groups reduced fat mass and increased fat-free mass percent.")

    def test_reserves_one_slot_and_keeps_original_jobs_unchanged(self):
        jobs = screen_shortlist(self.claim, [self.fat, self.waist, self.weight], 2)
        self.assertEqual([item["source_id"] for item in jobs], ["source-1", "source-3"])
        self.assertEqual(jobs[1]["source"]["metadata"]["reported_outcome_cue"]["quote"],
                         "Both groups reduced fat mass and increased fat-free mass percent.")
        self.assertNotIn("reported_outcome_cue", self.fat["source"]["metadata"])

    def test_holds_existing_sublist_when_outcome_cue_already_present(self):
        high_rank_fat = job("3", 1, self.fat["source"]["text"])
        jobs = screen_shortlist(self.claim, [self.waist, high_rank_fat], 2)
        self.assertEqual([item["source_id"] for item in jobs], ["source-3", "source-2"])

    def test_unknown_outcome_and_no_endpoint_hits_keep_original_ranking(self):
        jobs = screen_shortlist({**self.claim, "outcome": "low blood pressure"}, [self.waist, self.fat, self.weight], 2)
        self.assertEqual(jobs, [self.weight, self.waist])
        self.assertEqual(screen_shortlist(self.claim, [self.waist, self.weight], 1), [self.weight])

    def test_background_proxies_and_explicit_nonmeasurement_do_not_qualify(self):
        for text in (
            "BACKGROUND: Fat mass was reduced in earlier work. RESULTS: We measured body weight.",
            "RESULTS: We found reduced visceral fat mass.",
            "RESULTS: Participants lost liver fat while maintaining fat-free mass.",
            "RESULTS: Body fat was not measured.",
            "RESULTS: The trial did not assess fat mass and reported waist circumference.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(reported_body_fat(text))

    def test_null_result_can_still_measure_the_outcome(self):
        result = reported_body_fat("RESULTS: There was no difference in body-fat percentage.")
        self.assertEqual(result["section"], "results")

    def test_source_result_is_carried_into_the_core_criterion(self):
        finding = "Both groups reduced fat mass and increased fat-free mass percent."
        text = "METHODS: Fat mass was measured. RESULTS: " + finding
        card, = screen_shortlist(self.claim, [job("3", 1, text)], 1)
        self.assertEqual(card["source"]["metadata"]["reported_outcome_cue"]["section"], "methods")
        card["source"]["metadata"]["abstract_sha256"] = sha(text.encode())
        _, _, refs, aliases = bounded_request(self.claim, [card], 1)
        quote_id = next(iter(refs))
        response = {
            "facts": {"D1": {
                "design": "Test fixture", "population": "Test fixture",
                "intervention_comparator": "Test fixture", "outcomes": "Fat mass",
                "results": finding, "limitations": "The diet differs.", "quote_ids": [quote_id],
            }},
            "criteria": [{
                "requirement_id": req["requirement_id"], "conclusion": "insufficient_evidence",
                "applicability": "indirect", "evidence_strength": "limited",
                "rationale": "The study tested a different diet.", "quote_ids": [quote_id],
            } for req in claim_requirements(self.claim)],
            "summary": "The exact claim remains unresolved.", "evidence_gaps": [],
        }
        draft, notes = decode_bounded(response, self.claim, refs, aliases, "Test fixture.")
        core = draft["criteria"][0]
        self.assertIn(finding, core["rationale"])
        self.assertTrue(any(finding in cite["quote"] for cite in core["citations"]))
        self.assertEqual(notes["3"]["retained_outcome_result"]["quote"], finding)
        self.assertEqual(core["conclusion"], "insufficient_evidence")
        self.assertEqual(core["applicability"], "indirect")
        self.assertIsNone(draft["proposed_verdict"])

    def test_methods_only_cue_is_not_a_reported_result(self):
        text = "METHODS: Fat mass was measured. RESULTS: Body weight changed."
        self.assertIsNotNone(reported_body_fat(text))
        self.assertIsNone(reported_body_fat(text, results_only=True))

    def test_verification_uses_cue_to_break_ties_only_after_screening(self):
        fat, = screen_shortlist(self.claim, [self.weight, self.fat], 1)
        screens = {
            "label": "partial_match",
            "screening_assessment": {"outcome": {"match": "match"}},
        }
        primary = {**self.weight, **screens}
        candidate = {**fat, **screens}
        _, _, _, chosen = bounded_request(self.claim, [primary, candidate], 1)
        self.assertEqual(chosen["D1"]["source_id"], "source-3")
        _, _, _, chosen = bounded_request(
            self.claim, [primary, {**candidate, "label": "likely_unrelated"}], 1,
        )
        self.assertEqual(chosen["D1"]["source_id"], "source-1")
        _, _, _, chosen = bounded_request(
            self.claim, [primary, {**candidate, "screening_assessment": {"outcome": {"match": "partial"}}}], 1,
        )
        self.assertEqual(chosen["D1"]["source_id"], "source-1")
