from copy import deepcopy
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "scripts")
)

from run_video import Runner, Pending, fixed, read
from adjudicate_batch import decide
from apply_assessment_review import ReviewRecord, apply_review
from verification_schemas import assessment_hash
from test_review_revision import fixture


def response(value):
    return {
        "done": True,
        "done_reason": "stop",
        "prompt_eval_count": 100,
        "message": {
            "content": json.dumps(value)
        },
    }


class TestAutomaticRevisionLoop(unittest.TestCase):

    def setUp(self):

        temporary = TemporaryDirectory()

        self.addCleanup(temporary.cleanup)

        self.folder = Path(temporary.name)

        (
            self.draft,
            self.provenance,
            feedback,
            self.candidate
        ) = fixture()

        self.raw = feedback["raw_review"]

        self.claim = {
            **self.draft["claim"],
            "outcome": "fixture outcome"
        }

        self.accepted = deepcopy(self.raw)

        self.accepted.update(
            decision="accept",
            unresolved_objections=[],
            resolved_objections=[
                {
                    "problem": problem,
                    "resolution": "Synthetic test resolution."
                }
                for problem in (
                    "Check uncertainty.",
                    "Do not overstate findings.",
                    "Revised scientific interpretation requires a new independent scientific review.",
                )
            ],
        )

        env = patch.dict(
            os.environ,
            {"HEALTH_MODEL_BACKEND": "ollama"}
        )

        env.start()
        self.addCleanup(env.stop)

    def runner(self, replies, enabled=True):

        runner = Runner(NS(
            run_dir=str(self.folder / "run"),
            video=None,
            transcript=str(self.folder / "input.json"),
            model="offline-fixture",
            review_mode="model",
            max_new_calls=12,
            auto_revise=enabled,
        ))

        runner.ex = NS(
            source_text=lambda transcript: "Synthetic transcript",
            existing_condition_warning=lambda claim: None,

            request=Mock(side_effect=[
                item if isinstance(item, Exception)
                else response(item)
                for item in replies
            ]),
        )

        runner.adj = NS(
            decide=decide,
            assessment_hash=assessment_hash
        )

        runner.rv = NS(
            ReviewRecord=ReviewRecord,
            apply_review=Mock(wraps=apply_review)
        )

        runner.rt = NS(
            _generic_outcome=lambda outcome: False
        )

        runner.retrieve = Mock(return_value={
            "status": "awaiting_relevance_screening"
        })

        runner.sources = Mock(return_value=([], 0))

        runner.draft = Mock(return_value=(
            self.draft,
            self.provenance,
            "fixture"
        ))

        def workflow(args):

            approved = read(Path(
                read(Path(args.worklist))
                ["claims"][0]["candidate_reports"][0]
            ))

            result = decide(approved, "0" * 64)

            fixed(
                Path(args.run_dir) / "workflow-summary.json",
                {
                    "claims": [{
                        "status": result["status"],
                        "verdict": result["verdict"],
                        "adjudication": result,
                    }]
                }
            )

        runner.wf = NS(
            run=Mock(side_effect=workflow)
        )

        return runner

    def loop(self, runner):

        return runner.review_until_decision(
            self.claim,
            {},
            self.draft,
            self.provenance,
            "fixture",
            self.folder / "claim",
        )

    def test_revision_then_fresh_review_reaches_approval_gate(self):

        runner = self.runner([
            self.raw,
            self.candidate,
            self.accepted
        ])

        row = runner.claim(self.claim, {}, {})

        self.assertEqual(
            row["verdict"],
            "insufficient_evidence"
        )

        self.assertEqual(
            runner.ex.request.call_count,
            3
        )

        runner.rv.apply_review.assert_called_once()

        final_draft = runner.rv.apply_review.call_args.args[0]

        self.assertNotEqual(
            assessment_hash(final_draft),
            assessment_hash(self.draft)
        )

        self.assertEqual(
            final_draft["workflow_status"],
            "incomplete"
        )

        self.assertEqual(
            len(runner.review_journal("fixture-c1").actions),
            1
        )

    def test_restart_replays_revision_and_reviews(self):

        first = self.loop(self.runner([
            self.raw,
            self.candidate,
            self.accepted
        ]))

        resumed = self.runner([])

        second = self.loop(resumed)

        self.assertEqual(first, second)

        resumed.ex.request.assert_not_called()

        self.assertEqual(
            len(resumed.review_journal("fixture-c1").actions),
            1
        )

    def test_two_revisions_exhaust_budget_without_verdict(self):

        candidate2 = deepcopy(self.candidate)

        candidate2["summary"] = (
            "The reported change remains uncertain "
            "after reassessment."
        )

        runner = self.runner([
            self.raw,
            self.candidate,
            self.raw,
            candidate2,
            self.raw
        ])

        row = runner.claim(self.claim, {}, {})

        self.assertEqual(row["next_action"], "pause")

        self.assertEqual(
            row["route_reason"],
            "revision_budget_exhausted"
        )

        self.assertIsNone(row["verdict"])

        self.assertEqual(
            runner.ex.request.call_count,
            5
        )

        self.assertEqual(
            len(runner.review_journal("fixture-c1").actions),
            2
        )

        runner.rv.apply_review.assert_not_called()

    def test_interrupted_revision_resumes_without_double_charge(self):

        interrupted = self.runner([
            self.raw,
            OSError("Synthetic network error")
        ])

        with self.assertRaises(Pending):
            self.loop(interrupted)

        resumed = self.runner([
            self.candidate,
            self.accepted
        ])

        _, _, route, _, _ = self.loop(resumed)

        self.assertEqual(route.action, "accept")

        self.assertEqual(
            resumed.ex.request.call_count,
            2
        )

        self.assertEqual(
            len(resumed.review_journal("fixture-c1").actions),
            1
        )

    def test_disabled_auto_revision_preserves_manual_route(self):

        runner = self.runner(
            [self.raw],
            enabled=False
        )

        _, _, route, _, _ = self.loop(runner)

        self.assertEqual(route.action, "revise")

        self.assertEqual(runner.ex.request.call_count, 1)

        self.assertEqual(
            runner.review_journal("fixture-c1").actions,
            []
        )

    def test_retrieval_request_is_not_executed_as_revision(self):

        value = {
            **self.raw,
            "decision": "needs_more_evidence"
        }

        runner = self.runner([value])

        _, _, route, _, _ = self.loop(runner)

        self.assertEqual(route.action, "retrieve")

        self.assertEqual(runner.ex.request.call_count, 1)

        self.assertEqual(
            runner.review_journal("fixture-c1").actions,
            []
        )

    def test_incomplete_requirements_pause_without_reservation(self):

        value = {
            **self.raw,
            "claim_requirements_complete": False
        }

        runner = self.runner([value])

        _, _, route, _, _ = self.loop(runner)

        self.assertEqual(
            route.reason,
            "claim_requirements_need_separate_correction"
        )

        self.assertEqual(runner.ex.request.call_count, 1)

        self.assertEqual(
            runner.review_journal("fixture-c1").actions,
            []
        )

    def test_loop_stops_if_executor_returns_repeated_assessment(self):

        runner = self.runner([self.raw])

        runner.revise = Mock(return_value=(
            {
                "draft": self.draft,
                "provenance": self.provenance
            },
            None
        ))

        _, _, route, _, _ = self.loop(runner)

        self.assertEqual(
            route.reason,
            "revision_cycle_detected"
        )

        runner.revise.assert_called_once()


if __name__ == "__main__":
    unittest.main()