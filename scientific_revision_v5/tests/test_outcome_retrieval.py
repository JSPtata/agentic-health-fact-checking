"""Offline checks for the exploratory query and the fixed screening budget."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from retrieval_controller import compile_plan
from screen_relevance_batch import ranked_screen_jobs
from select_screening_sources import screen_shortlist, semantic_order


class OutcomeQueryTests(unittest.TestCase):
    def setUp(self):
        self.claim = {
            "claim_text": "Adults eating meat, fish, eggs, vegetables and fruit lose a lot of fat.",
            "exposure": "eating meat, fish, eggs, vegetables and fruit",
            "context": "Adults", "outcome": "lose a lot of fat",
        }
        self.terms = {
            "exposure_terms": ["meat consumption", "fish consumption", "fruit consumption"],
            "outcome_terms": ["weight loss", "fat reduction"], "context_terms": [],
        }

    def test_preserves_focused_query_and_targets_measurement_in_second_query(self):
        focused, discovery = compile_plan(self.claim, self.terms)
        self.assertIn('"Adults"[tiab]', focused)
        self.assertIn('"lose a lot of fat"[tiab]', focused)
        self.assertIn('"weight loss"[tiab]', focused)
        self.assertEqual(discovery, (
            '(("eggs"[tiab] OR "fish"[tiab] OR "meat"[tiab]) AND '
            '("fruit"[tiab] OR "vegetables"[tiab])) AND ("fat mass"[tiab] OR "body fat"[tiab])'
        ))

    def test_explicit_diet_probes_survive_component_relaxation(self):
        terms = {**self.terms, "exposure_terms": ["meat", "fish", "whole foods diet"]}
        _, discovery = compile_plan(self.claim, terms)
        self.assertIn('"whole foods diet"[tiab]', discovery)
        self.assertNotIn("weight loss", discovery)
        self.assertNotIn("paleolithic", discovery)

    def test_non_diet_intervention_retains_its_own_exposure(self):
        claim = {"claim_text": "Walking reduces body fat.", "exposure": "Walking",
                 "outcome": "reduces body fat"}
        _, discovery = compile_plan(claim, {**self.terms, "exposure_terms": ["exercise"]})
        self.assertIn('("Walking"[tiab] OR "exercise"[tiab])', discovery)
        self.assertIn('"fat mass"[tiab]', discovery)
        self.assertNotIn("fruit", discovery)

    def test_other_outcomes_keep_original_broad_query(self):
        for outcome in ("lose weight", "gain fat-free mass", "reduce visceral fat mass"):
            claim = {**self.claim, "claim_text": self.claim["claim_text"].replace("lose a lot of fat", outcome),
                     "outcome": outcome}
            focused, broad = compile_plan(claim, self.terms)
            self.assertEqual(focused, broad + ' AND ("Adults"[tiab])')
            self.assertIn('"weight loss"[tiab]', broad)
            self.assertNotIn('"body fat"[tiab]', broad)

    def test_grounding_and_term_validation_still_apply(self):
        with self.assertRaisesRegex(ValueError, "grounded"):
            compile_plan({**self.claim, "exposure": "another diet"}, self.terms)
        with self.assertRaisesRegex(ValueError, "neutral concepts"):
            compile_plan(self.claim, {**self.terms, "outcome_terms": ["fat[tiab]"]})


class SavedRankingTests(unittest.TestCase):
    def test_replay_copied_pilot_and_reject_changed_input(self):
        source = next((ROOT / "data/processed/claim-contract-pilot-v1/claims").glob("*/ranking/ranking-summary.json"))
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder) / "copied"
            shutil.copytree(source.parent.parent, run)
            summary = run / "ranking/ranking-summary.json"
            jobs, _ = ranked_screen_jobs(summary, [], relocated=True)
            baseline = sorted(jobs, key=semantic_order)[:3]
            chosen = screen_shortlist(jobs[0]["claim"], jobs, 3)
            self.assertEqual(len(chosen), 3)
            self.assertEqual(chosen[:2], baseline[:2])
            self.assertEqual(baseline[2]["source"]["metadata"]["pmid"], "33916669")
            article = chosen[2]["source"]
            self.assertEqual(article["metadata"]["pmid"], "25178568")
            cue = article["metadata"]["reported_outcome_cue"]
            self.assertTrue(cue["amount_cue"])
            self.assertIn(cue["quote"], article["text"])
            self.assertIn("fat mass (mean difference in change, -1.5%", cue["quote"])
            evidence = run / "retrieval/evidence-input.json"
            evidence.write_bytes(evidence.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "Saved source or ranking changed"):
                ranked_screen_jobs(summary, [], relocated=True)

    def test_relocated_paths_cannot_escape_run(self):
        with tempfile.TemporaryDirectory() as folder:
            summary = Path(folder) / "ranking/ranking-summary.json"
            summary.parent.mkdir()
            summary.write_text(json.dumps({
                "workflow_path": "/archive/run/workflow.json",
                "claims": [{
                    "claim_id": "example", "status": "passage_ranked",
                    "passage_report": "/archive/run/../other/report.json",
                    "passage_report_sha256": "0" * 64,
                }],
            }))
            with self.assertRaisesRegex(ValueError, "leaves the copied run"):
                ranked_screen_jobs(summary, [], relocated=True)
