"""Offline checks for the exploratory query and the fixed screening budget."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import retrieval_controller
import extract_claims
from retrieval_controller import compile_plan, exploratory_outcome_plan
from run_video import Runner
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


class ExploratoryDrynessTests(unittest.TestCase):
    claim = {
        "claim_id": "dryness-test",
        "claim_text": "Dry foods cause only dryness within our own bodies. These are your highly processed foods like chips. Eat whole grains.",
        "exposure": "Eat whole grains",
        "outcome": None,
    }

    def test_only_recognized_ambiguous_outcomes_get_interpretations(self):
        plan = exploratory_outcome_plan(self.claim)
        self.assertEqual(len(plan), 2)
        self.assertTrue(all(probe["query"].startswith('("highly processed foods"[tiab]') for probe in plan))
        self.assertTrue(all('"ultra-processed foods"[tiab]' in probe["query"] for probe in plan))
        self.assertIn('"skin hydration"[tiab]', plan[0]["query"])
        self.assertIn('"dehydration"[tiab]', plan[1]["query"])
        for outcome in ("dry skin", "general health"):
            claim = {**self.claim, "claim_text": f"Whole grains affect {outcome}.",
                     "exposure": "Whole grains", "outcome": outcome}
            self.assertEqual(exploratory_outcome_plan(claim), [])

    def test_report_keeps_candidates_out_of_verification_and_reuses_cache(self):
        plan = exploratory_outcome_plan(self.claim)
        searches = [
            {"query": plan[0]["query"], "total_matches": "1", "returned_pmids": ["1"]},
            {"query": plan[1]["query"], "total_matches": "0", "returned_pmids": []},
        ]
        with tempfile.TemporaryDirectory() as folder, patch.object(
            retrieval_controller, "collect", return_value=(
                searches, {"1"}, {"1"}, {"1": {"pmid": "1", "text": "Test abstract."}},
            )
        ) as collect, patch.object(retrieval_controller, "query_plan") as planner, patch.dict(
            "os.environ", {"NCBI_EMAIL": "test@example.org"},
        ):
            runner = Runner(SimpleNamespace(
                run_dir=folder, video=None, transcript=Path(folder) / "input.json",
                max_new_calls=0, model="qwen3:4b", open_report=False,
            ))
            runner.rt = retrieval_controller
            runner.ex = extract_claims
            row = runner.claim(self.claim, {}, {})
            self.assertEqual(row, runner.claim(self.claim, {}, {}))
            self.assertEqual(collect.call_count, 1)
            self.assertEqual(collect.call_args.kwargs["results_per_query"], 5)
            planner.assert_not_called()
            self.assertEqual(row["status"], "claim_clarification_required")
            self.assertIsNone(row["verdict"])
            retrieval = row["exploratory_retrieval"]
            self.assertEqual(retrieval["explorations"][0]["usable_pmids"], ["1"])
            self.assertEqual(retrieval["explorations"][1]["usable_pmids"], [])
            self.assertTrue(Path(retrieval["exploratory_path"]).is_file())
            self.assertFalse(list(Path(folder).rglob("evidence-input.json")))
            runner.state["claims"] = [row]
            self.assertEqual(runner.report(), 2)
            report = (Path(folder) / "final-report.md").read_text()
            self.assertIn("Skin dryness or hydration", report)
            self.assertIn("Whole-body hydration", report)


class ClaimDirectionTests(unittest.TestCase):
    def test_existing_deficiency_pauses_before_any_search(self):
        claim = {
            "claim_id": "new-video-c001",
            "claim_text": "many people have vitamin D3 deficiency all of them are taking shots of D3, they are eating gholia",
            "outcome": "vitamin D3 deficiency",
            "exposure": "taking shots of D3",
        }
        with tempfile.TemporaryDirectory() as folder:
            runner = Runner(SimpleNamespace(
                run_dir=folder, video=None, transcript=Path(folder) / "input.json",
                max_new_calls=0, open_report=False,
            ))
            runner.ex = extract_claims
            with patch.object(runner, "retrieve") as retrieve:
                row = runner.claim(claim, {}, {})
                retrieve.assert_not_called()
            self.assertEqual(row["status"], "claim_clarification_required")
            self.assertIsNone(row["verdict"])
            runner.state["claims"] = [row]
            self.assertEqual(runner.report(), 2)
        treatment_claim = {
            **claim,
            "claim_text": "Taking shots of D3 can resolve vitamin D3 deficiency.",
            "outcome": "resolve vitamin D3 deficiency",
        }
        self.assertIsNone(extract_claims.existing_condition_warning(treatment_claim))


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
