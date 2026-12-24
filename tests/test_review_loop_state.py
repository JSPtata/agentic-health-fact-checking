from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "scripts")
)

from run_video import Runner, read
from review_loop_state import ReviewJournal


def feedback(decision="revise", **changes):
    value = {
        "decision": decision,
        "extraction_faithful": True,
        "claim_requirements_complete": True,
        "unresolved_objections": [],
    }

    value.update(changes)
    return value


class TestReviewLoopState(unittest.TestCase):

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def runner(self):
        return Runner(NS(
            run_dir=str(self.folder / "run"),
            video=None,
            transcript=str(self.folder / "transcript.json"),
            model="offline-fixture",
            review_mode="model",
            max_new_calls=10,
        ))

    def journal(self, claim_id="c001"):
        return self.runner().review_journal(claim_id)

    def test_reservation_survives_restart(self):

        first = self.journal().reserve(
            "request-A", feedback()
        )

        self.assertEqual(first["status"], "started")

        resumed = self.journal().reserve(
            "request-A", feedback()
        )

        self.assertEqual(first, resumed)
        self.assertEqual(len(self.journal().actions), 1)

    def test_completion_is_idempotent(self):

        self.journal().reserve("request-A", feedback())

        done = self.journal().complete(
            "request-A", "revision/manifest.json"
        )

        self.assertEqual(
            self.journal().complete(
                "request-A", "revision/manifest.json"
            ),
            done
        )

        self.assertEqual(done["status"], "completed")

        self.assertEqual(
            self.journal().route("request-A", feedback()).reason,
            "review_action_already_completed",
        )

        with self.assertRaises(ValueError):
            self.journal().complete("request-A", "different.json")

    def test_budgets_persist_and_are_independent(self):

        for decision, prefix in (
            ("revise", "revision"),
            ("needs_more_evidence", "retrieval")
        ):
            for i in range(2):
                request = f"{prefix}-{i}"

                self.journal().reserve(
                    request,
                    feedback(decision)
                )

                self.journal().complete(
                    request,
                    f"{request}/manifest.json"
                )

            result = self.journal().route(
                f"{prefix}-3",
                feedback(decision)
            )

            self.assertEqual(result.action, "pause")

            self.assertEqual(
                result.reason,
                f"{prefix}_budget_exhausted"
            )

        self.assertEqual(len(self.journal().actions), 4)

        self.assertEqual(
            self.journal().route(
                "accept", feedback("accept")
            ).action,
            "accept"
        )

    def test_second_action_blocked_while_one_started(self):

        self.journal().reserve("request-A", feedback())

        result = self.journal().route(
            "request-B",
            feedback("needs_more_evidence")
        )

        self.assertEqual(
            result.reason,
            "unfinished_review_action"
        )

        with self.assertRaises(ValueError):
            self.journal().reserve(
                "request-B",
                feedback("needs_more_evidence")
            )

    def test_claims_have_separate_histories(self):

        self.journal("c001").reserve("request-A", feedback())

        self.assertEqual(
            self.journal("c002").actions,
            []
        )

        self.assertEqual(
            self.journal("c002").route(
                "request-B", feedback()
            ).action,
            "revise"
        )

    def test_changed_feedback_is_rejected(self):

        self.journal().reserve("request-A", feedback())

        with self.assertRaises(ValueError):
            self.journal().route(
                "request-A",
                feedback("needs_more_evidence")
            )

    def test_non_action_cannot_be_reserved(self):

        for value in (
            feedback("accept"),
            feedback(extraction_faithful=False)
        ):
            with self.assertRaises(ValueError):
                self.journal().reserve("request-A", value)

    def test_unknown_action_cannot_be_completed(self):

        with self.assertRaises(ValueError):
            self.journal().complete("missing", "manifest.json")

    def test_invalid_history_fails_closed(self):

        with self.assertRaises(ValueError):
            ReviewJournal(
                [{"status": "unknown"}],
                Mock()
            )

    def test_review_replay_keeps_raw_feedback_immutable(self):

        runner = self.runner()

        runner.ex = NS(
            source_text=lambda transcript: "Fixture"
        )

        raw = feedback()

        record = {
            "draft_assessment_sha256": "0" * 64
        }

        runner.call = Mock(return_value=(raw, record))

        claim = {
            "claim_id": "c001",
            "claim_text": "Fixture"
        }

        directory = self.folder / "claim"

        route, _, path = runner.review(
            claim, {}, {}, "fixture", directory
        )

        self.assertEqual(route.action, "revise")

        original = path.read_bytes()

        request_hash = read(path)["request_sha256"]

        journal = runner.review_journal("c001")

        journal.reserve(request_hash, raw)

        journal.complete(
            request_hash,
            "revision/manifest.json"
        )

        route, _, replay_path = runner.review(
            claim, {}, {}, "fixture", directory
        )

        self.assertEqual(
            route.reason,
            "review_action_already_completed"
        )

        self.assertEqual(
            replay_path.read_bytes(),
            original
        )


if __name__ == "__main__":
    unittest.main()