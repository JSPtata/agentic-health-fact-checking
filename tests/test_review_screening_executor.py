import json
import os
import sys
import unittest

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "scripts")
)

from run_video import Runner, Pending, sha


def response(value):
    return {
        "done": True,
        "done_reason": "stop",
        "prompt_eval_count": 100,
        "message": {"content": json.dumps(value)},
    }


class TestAutomaticTargetedScreening(unittest.TestCase):

    def setUp(self):

        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

        env = patch.dict(
            os.environ,
            {"HEALTH_MODEL_BACKEND": "ollama"}
        )

        env.start()
        self.addCleanup(env.stop)

        self.claim = {
            "claim_id": "fixture-c1",
            "claim_text": "Stretch after waking improves circulation.",
            "exposure": "Stretch",
            "outcome": "circulation",
            "context": None,
        }

        self.target = {
            "criterion_id": "C2",
            "criterion_wording": "Assess time since waking",
            "gap_type": "timing",
            "gap": "Timing unclear",
        }

        abstract = (
            "Synthetic trial measured circulation "
            "after stretching immediately upon waking."
        )

        self.article = {
            "pmid": "1",
            "title": "Synthetic abstract",
            "kind": "pubmed_abstract",
            "abstract": abstract,
            "abstract_sha256": sha(abstract.encode()),
            "abstract_available": True,
        }

        self.evidence = {
            "claims": [{
                **self.claim,
                "evidence": [self.article]
            }],
            "searches": [{
                "returned_pmids": ["1", "9"],
                "targets": [self.target]
            }],
        }

        self.assessment = {
            "exposure": {
                "match": "match", "quote_ids": ["Q1"]
            },
            "outcome": {
                "match": "match", "quote_ids": ["Q1"]
            },
            "context": {
                "match": "match", "quote_ids": ["Q1"]
            },
            "needs_scope_clarification": False,
            "reason": "Synthetic result.",
            "gaps": [],
        }

        self.path = (
            self.folder / "run"
            / "targeted-retrieval"
            / "evidence-input.json"
        )

    def write_evidence(self):

        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.evidence))

        return {
            "status": "awaiting_relevance_screening",
            "evidence_sha256": sha(self.path.read_bytes()),
            "adjudication_allowed": False,
        }

    def runner(self, replies, budget=4):

        runner = Runner(NS(
            run_dir=str(self.folder / "run"),
            video=None,
            transcript=str(self.folder / "input.json"),
            model="offline-fixture",
            max_new_calls=budget,
        ))

        runner.ex = NS(
            request=Mock(
                side_effect=[response(v) for v in replies]
            )
        )

        return runner

    def add_second_target(self):

        second = {
            **self.target,
            "criterion_id": "C3",
            "criterion_wording": "Assess study design",
            "gap_type": "study_design",
        }

        self.evidence["searches"][0]["targets"].append(second)

    def screen(self, runner, retrieval):

        return runner.screen_targeted(
            self.claim, retrieval, self.path
        )

    def test_multiple_criteria_and_unavailable_abstract(self):

        self.add_second_target()

        empty = {
            **self.article,
            "pmid": "2",
            "abstract": "",
            "abstract_sha256": sha(b""),
            "abstract_available": False,
        }

        self.evidence["claims"][0]["evidence"].append(empty)
        self.evidence["searches"][0]["returned_pmids"].append("2")

        retrieval = self.write_evidence()
        runner = self.runner([self.assessment, self.assessment])

        report, notes_path, report_path = self.screen(
            runner, retrieval
        )

        self.assertEqual(runner.ex.request.call_count, 2)
        self.assertEqual(report["method"], "model")
        self.assertFalse(report["adjudication_allowed"])

        self.assertEqual(
            report["status"],
            "reverification_candidates_available"
        )

        self.assertEqual(
            report["notes_sha256"],
            sha(notes_path.read_bytes())
        )

        self.assertEqual(
            json.loads(report_path.read_bytes()),
            report
        )

        for row in report["criteria"]:
            self.assertEqual(
                row["reverification_candidate_pmids"], ["1"]
            )
            self.assertEqual(
                row["screens"][1]["label"], "abstract_unavailable"
            )
            self.assertEqual(
                row["returned_pmids_outside_candidate_snapshot"],
                ["9"]
            )

    def test_partial_stays_unresolved(self):

        partial = deepcopy(self.assessment)
        partial["context"]["match"] = "partial"

        runner = self.runner([partial])

        report, _, _ = self.screen(
            runner,
            self.write_evidence()
        )

        self.assertEqual(
            report["status"],
            "no_reverification_candidates"
        )
        self.assertFalse(report["adjudication_allowed"])

    def test_fabricated_quote_retried(self):

        bad = deepcopy(self.assessment)
        bad["outcome"]["quote_ids"] = ["Q999"]

        runner = self.runner([bad, self.assessment])

        report, _, _ = self.screen(
            runner,
            self.write_evidence()
        )

        self.assertEqual(runner.ex.request.call_count, 2)

        self.assertEqual(
            report["status"],
            "reverification_candidates_available"
        )

    def test_timing_cannot_be_not_applicable(self):

        bad = deepcopy(self.assessment)

        bad["context"] = {
            "match": "not_applicable",
            "quote_ids": []
        }

        runner = self.runner([bad, bad])

        with self.assertRaises(Pending):
            self.screen(runner, self.write_evidence())

        self.assertEqual(runner.ex.request.call_count, 2)

        self.assertFalse(
            (self.path.parent / "model-screening").exists()
        )

    def test_resume_and_replay(self):

        self.add_second_target()
        retrieval = self.write_evidence()

        first = self.runner([self.assessment], budget=1)

        with self.assertRaises(Pending):
            self.screen(first, retrieval)

        self.assertFalse(
            (self.path.parent / "model-screening").exists()
        )

        second = self.runner([self.assessment], budget=1)

        report, _, _ = self.screen(second, retrieval)

        self.assertEqual(second.ex.request.call_count, 1)

        replay = self.runner([], budget=0)

        self.assertEqual(
            self.screen(replay, retrieval)[0],
            report
        )

        replay.ex.request.assert_not_called()

    def test_missing_cache_after_completion_fails_closed(self):

        retrieval = self.write_evidence()
        runner = self.runner([self.assessment])

        self.screen(runner, retrieval)

        runner.state["calls"].clear()

        with self.assertRaisesRegex(ValueError, "cache missing"):
            self.screen(runner, retrieval)

        self.assertEqual(runner.ex.request.call_count, 1)

    def test_stale_evidence_rejected_before_model(self):

        retrieval = self.write_evidence()

        self.path.write_bytes(self.path.read_bytes() + b" ")

        runner = self.runner([])

        with self.assertRaises(ValueError):
            self.screen(runner, retrieval)

        runner.ex.request.assert_not_called()

    def test_wrong_claim_rejected_before_model(self):

        retrieval = self.write_evidence()

        self.claim["claim_text"] = "Different wording."

        runner = self.runner([])

        with self.assertRaisesRegex(ValueError, "claim changed"):
            self.screen(runner, retrieval)

        runner.ex.request.assert_not_called()

    def test_modified_notes_rejected_on_replay(self):

        retrieval = self.write_evidence()
        runner = self.runner([self.assessment])

        _, notes_path, _ = self.screen(runner, retrieval)

        notes_path.write_bytes(notes_path.read_bytes() + b" ")

        replay = self.runner([], budget=0)

        with self.assertRaisesRegex(
            ValueError,
            "Immutable screening artifact changed"
        ):
            self.screen(replay, retrieval)

        replay.ex.request.assert_not_called()

    def test_scope_limit_rejects_excess_pairs(self):

        articles = [
            {**self.article, "pmid": str(i)}
            for i in range(1, 42)
        ]

        self.evidence["claims"][0]["evidence"] = articles

        self.evidence["searches"][0]["returned_pmids"] = [
            article["pmid"] for article in articles
        ]

        runner = self.runner([])

        with self.assertRaisesRegex(
            ValueError,
            "Invalid targeted screening scope"
        ):
            self.screen(runner, self.write_evidence())

        runner.ex.request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
