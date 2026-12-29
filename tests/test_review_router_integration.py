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

from run_video import Runner, Pending, read, sha


def feedback(**changes):
    value = {
        "decision": "accept",
        "extraction_faithful": True,
        "claim_requirements_complete": True,
        "summary": "Synthetic offline feedback",
        "criterion_reviews": [
            {
                "criterion_id": "c1",
                "rationale": "Fixture"
            }
        ],
        "resolved_objections": [],
        "unresolved_objections": [],
    }

    value.update(changes)
    return value


class TestReviewRouterIntegration(unittest.TestCase):

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        self.folder = Path(temporary.name)

        self.runner = Runner(NS(
            run_dir=str(self.folder / "run"),
            video=None,
            transcript=str(self.folder / "transcript.json"),
            model="offline-fixture",
            max_new_calls=10,
            review_mode="model",
        ))

        env = patch.dict(
            os.environ,
            {"HEALTH_MODEL_BACKEND": "ollama"}
        )
        env.start()
        self.addCleanup(env.stop)

        self.claim = {
            "claim_id": "test-c001",
            "claim_text": "Fixture claim",
            "outcome": "fixture outcome",
        }

        self.draft = {
            "claim": self.claim,
            "summary": "First draft",
        }

        self.provenance = {"fixture": True}

        self.runner.ex = NS(
            request=Mock(),
            source_text=lambda transcript: "Fixture transcript",
            existing_condition_warning=lambda claim: None,
        )

        self.runner.rt = NS(
            _generic_outcome=lambda outcome: False
        )

        self.runner.adj = NS(
            assessment_hash=lambda draft: sha(
                json.dumps(draft, sort_keys=True).encode()
            ),
            decide=Mock(),
        )

        self.runner.rv = NS(
            ReviewRecord=Mock(),
            apply_review=Mock()
        )

        self.runner.retrieve = Mock(return_value={
            "status": "awaiting_relevance_screening"
        })

        self.runner.sources = Mock(return_value=([], 0))

        self.runner.draft = Mock(return_value=(
            self.draft,
            self.provenance,
            "fixture"
        ))

    def set_feedback(self, **changes):
        self.runner.ex.request.return_value = {
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": 100,
            "message": {
                "content": json.dumps(feedback(**changes))
            },
        }

    def assert_not_adjudicated(self):
        self.runner.rv.apply_review.assert_not_called()
        self.runner.adj.decide.assert_not_called()

    def test_retrieval_feedback_preserved(self):
        self.set_feedback(decision="needs_more_evidence")

        row = self.runner.claim(self.claim, {}, {})

        self.assertEqual(row["next_action"], "retrieve")
        self.assertIsNone(row["verdict"])

        artifact = read(Path(row["review_feedback_path"]))

        self.assertEqual(
            artifact["raw_review"]["decision"],
            "needs_more_evidence"
        )

        self.assertEqual(
            artifact["review_record"]["decision"],
            "revise"
        )

        self.assert_not_adjudicated()

    def test_revision_stops_before_adjudication(self):
        self.set_feedback(decision="revise")

        row = self.runner.claim(self.claim, {}, {})

        self.assertEqual(row["next_action"], "revise")
        self.assertIsNone(row["verdict"])
        self.assert_not_adjudicated()

    def test_bad_extraction_pauses(self):
        self.set_feedback(extraction_faithful=False)

        row = self.runner.claim(self.claim, {}, {})

        self.assertEqual(row["next_action"], "pause")
        self.assertIsNone(row["verdict"])
        self.assert_not_adjudicated()

    def test_major_objection_blocks_acceptance(self):
        self.set_feedback(unresolved_objections=[
            {
                "severity": "major",
                "problem": "Synthetic unresolved issue"
            }
        ])

        row = self.runner.claim(self.claim, {}, {})

        self.assertEqual(row["next_action"], "revise")
        self.assertIsNone(row["verdict"])
        self.assert_not_adjudicated()

    def test_accept_still_requires_existing_validation(self):
        self.set_feedback()

        self.runner.rv.apply_review.side_effect = ValueError(
            "Validation blocked"
        )

        with self.assertRaisesRegex(
            ValueError,
            "Validation blocked"
        ):
            self.runner.claim(self.claim, {}, {})

        self.runner.rv.apply_review.assert_called_once()
        self.runner.adj.decide.assert_not_called()

    def test_same_request_cached_changed_draft_reviewed(self):
        self.set_feedback(decision="revise")

        directory = self.folder / "claim"

        first = self.runner.review(
            self.claim, {}, self.draft, "fixture", directory
        )

        again = self.runner.review(
            self.claim, {}, self.draft, "fixture", directory
        )

        revised = {
            **self.draft,
            "summary": "Second draft"
        }

        second = self.runner.review(
            self.claim, {}, revised, "fixture", directory
        )

        self.assertEqual(first[2], again[2])
        self.assertNotEqual(first[2], second[2])

        self.assertEqual(
            self.runner.ex.request.call_count,
            2
        )

        self.assertEqual(
            len(self.runner.state["calls"]),
            2
        )

    def test_manual_pause_preserved(self):
        self.runner.a.review_mode = "pause"

        with self.assertRaises(Pending):
            self.runner.claim(self.claim, {}, {})

        self.runner.ex.request.assert_not_called()
        self.assert_not_adjudicated()


if __name__ == "__main__":
    unittest.main()