from copy import deepcopy
import json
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

from adjudicate_batch import decide
from verification_schemas import assessment_hash, sha
from review_revision import prepare_revision
from run_video import Runner, Pending, fixed


def fixture():

    # Synthetic software-test fixture, not a real research paper.
    text = (
        "The trial reported an uncertain change "
        "in the measured test outcome."
    )

    sid = "PMID:1"

    draft = {
        "schema_version": "adjudication-ready-v1",
        "workflow_status": "incomplete",
        "claim": {
            "claim_id": "fixture-c1",
            "claim_text": "Fixture intervention changes outcome."
        },
        "criteria": [{
            "criterion_id": "C1",
            "wording": "Assess the outcome",
            "role": "core",
            "conclusion": "insufficient_evidence",
            "applicability": "unclear",
            "evidence_strength": "limited",
            "rationale": "Original unapproved assessment.",
            "citations": [{
                "source_id": sid,
                "quote": text
            }],
        }],
        "sources": {
            sid: {
                "text": text,
                "text_sha256": sha(text.encode())
            }
        },
        "summary": "Original unapproved assessment.",
        "evidence_gaps": [
            "Bounded assessment of 1 abstract"
        ],
        "proposed_verdict": None,
    }

    digest = assessment_hash(draft)

    draft["review"] = {
        "decision": "revise",
        "reviewer": "fixture",
        "method": "model",
        "claim_requirements_complete": False,
        "assessment_sha256": digest,
        "unresolved_objections": [{
            "severity": "major",
            "problem": "Check uncertainty."
        }],
    }

    provenance = {
        "profile": "claim-criteria-draft-v1",
        "claim_id": "fixture-c1",
        "assessment_sha256": digest,
        "source_snapshots": {
            sid: {"text_sha256": sha(text.encode())}
        },
        "coverage": "Bounded assessment of 1 abstract",
    }

    feedback = {
        "claim_id": "fixture-c1",
        "draft_assessment_sha256": digest,
        "request_sha256": "a" * 64,
        "raw_review": {
            "decision": "revise",
            "extraction_faithful": True,
            "claim_requirements_complete": True,
            "summary": "Clarify uncertainty.",
            "criterion_reviews": [{
                "criterion_id": "C1",
                "rationale": "Check uncertainty."
            }],
            "unresolved_objections": [{
                "severity": "major",
                "problem": "Do not overstate findings."
            }],
            "resolved_objections": [],
        },
        "review_record": {
            "claim_id": "fixture-c1",
            "draft_assessment_sha256": digest
        },
    }

    candidate = {
        "source_appraisals": [{
            "source_id": sid,
            "outcome_relation": "unclear",
            "measured_endpoint": "Test outcome",
            "reported_finding": text,
            "study_context": "Synthetic trial fixture",
            "timing": "Not reported",
            "limitations": "Uncertain result",
            "quote_ids": ["D1-Q1"],
        }],
        "criteria": [{
            "criterion_id": "C1",
            "conclusion": "insufficient_evidence",
            "applicability": "unclear",
            "evidence_strength": "limited",
            "rationale": (
                "The reported outcome is uncertain "
                "and does not establish the claim."
            ),
            "quote_ids": ["D1-Q1"],
        }],
        "summary": (
            "The source reports an uncertain change "
            "in the test outcome."
        ),
        "evidence_gaps": ["Uncertain result"],
        "next_action": "scientific_review",
        "targeted_gaps": [],
    }

    return draft, provenance, feedback, candidate


class TestReviewRevision(unittest.TestCase):

    def prepare(self, draft, provenance, feedback):

        return prepare_revision(
            draft,
            provenance,
            feedback,
            lambda text: {"Q1": text},
            decide
        )

    def test_revision_preserves_identity_and_remains_unapproved(self):

        draft, provenance, feedback, candidate = fixture()

        original = deepcopy(draft)

        prompt, _, validate = self.prepare(
            draft, provenance, feedback
        )

        result = validate(candidate)

        revised = result["draft"]

        self.assertIn("Do not overstate findings.", prompt)

        self.assertEqual(
            revised["sources"],
            draft["sources"]
        )

        self.assertEqual(
            revised["claim"],
            draft["claim"]
        )

        self.assertEqual(
            revised["criteria"][0]["wording"],
            draft["criteria"][0]["wording"]
        )

        self.assertEqual(
            result["provenance"]["assessment_sha256"],
            assessment_hash(revised)
        )

        self.assertEqual(
            result["provenance"]["source_snapshots"],
            provenance["source_snapshots"]
        )

        self.assertEqual(
            decide(revised, "0" * 64)["status"],
            "blocked"
        )

        self.assertIsNone(
            decide(revised, "0" * 64)["verdict"]
        )

        self.assertIn(
            "Do not overstate findings.",
            [
                o["problem"]
                for o in revised["review"]["unresolved_objections"]
            ]
        )

        self.assertEqual(draft, original)

    def test_unknown_quote_rejected(self):

        draft, provenance, feedback, candidate = fixture()

        _, _, validate = self.prepare(
            draft, provenance, feedback
        )

        candidate["criteria"][0]["quote_ids"] = ["D9-Q1"]

        with self.assertRaises(ValueError):
            validate(candidate)

    def test_stale_feedback_rejected(self):

        draft, provenance, feedback, _ = fixture()

        feedback["draft_assessment_sha256"] = "f" * 64

        with self.assertRaises(ValueError):
            self.prepare(draft, provenance, feedback)

    def test_missing_criteria_require_manual_correction(self):

        draft, provenance, feedback, _ = fixture()

        feedback["raw_review"]["claim_requirements_complete"] = False

        with self.assertRaisesRegex(
            ValueError, "Missing claim requirements"
        ):
            self.prepare(draft, provenance, feedback)

    def test_stale_source_snapshot_rejected(self):

        draft, provenance, feedback, _ = fixture()

        provenance["source_snapshots"]["PMID:1"]["text_sha256"] = "f" * 64

        with self.assertRaises(ValueError):
            self.prepare(draft, provenance, feedback)

    def test_retrieval_request_not_treated_as_revision(self):

        draft, provenance, feedback, _ = fixture()

        feedback["raw_review"]["decision"] = "needs_more_evidence"

        with self.assertRaisesRegex(
            ValueError, "does not authorize"
        ):
            self.prepare(draft, provenance, feedback)


class TestRevisionExecutor(unittest.TestCase):

    def setUp(self):

        import os

        temporary = TemporaryDirectory()

        self.addCleanup(temporary.cleanup)

        self.folder = Path(temporary.name)

        (
            self.draft,
            self.provenance,
            self.feedback,
            self.candidate
        ) = fixture()

        self.feedback_path = fixed(
            self.folder / "feedback.json",
            self.feedback
        )

        env = patch.dict(
            os.environ,
            {"HEALTH_MODEL_BACKEND": "ollama"}
        )

        env.start()
        self.addCleanup(env.stop)

    def runner(self):

        runner = Runner(NS(
            run_dir=str(self.folder / "run"),
            video=None,
            transcript=str(self.folder / "input.json"),
            model="offline-fixture",
            max_new_calls=4,
        ))

        runner.adj = NS(decide=decide)

        runner.ex = NS(request=Mock(return_value={
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": 100,
            "message": {
                "content": json.dumps(self.candidate)
            },
        }))

        return runner

    def test_revision_executes_once_and_replays_after_restart(self):

        first = self.runner()

        result, path = first.revise(
            self.draft,
            self.provenance,
            self.feedback_path
        )

        self.assertEqual(first.ex.request.call_count, 1)

        entry = first.review_journal("fixture-c1").find(
            self.feedback["request_sha256"]
        )

        self.assertEqual(entry["status"], "completed")

        resumed = self.runner()

        replayed, same_path = resumed.revise(
            self.draft,
            self.provenance,
            self.feedback_path
        )

        self.assertEqual(result, replayed)

        self.assertEqual(path, same_path)

        resumed.ex.request.assert_not_called()

        self.assertEqual(
            len(resumed.review_journal("fixture-c1").actions),
            1
        )

    def test_completed_revision_missing_cache_cannot_regenerate(self):

        first = self.runner()

        first.revise(
            self.draft,
            self.provenance,
            self.feedback_path
        )

        first.state["calls"].clear()

        first.save()

        resumed = self.runner()

        with self.assertRaisesRegex(
            ValueError,
            "cannot be safely replayed"
        ):
            resumed.revise(
                self.draft,
                self.provenance,
                self.feedback_path
            )

        resumed.ex.request.assert_not_called()

    def test_failed_request_leaves_reserved_action(self):

        runner = self.runner()

        runner.ex.request.side_effect = OSError(
            "synthetic transport failure"
        )

        with self.assertRaises(Pending):

            runner.revise(
                self.draft,
                self.provenance,
                self.feedback_path
            )

        entry = self.runner().review_journal("fixture-c1").find(
            self.feedback["request_sha256"]
        )

        self.assertEqual(entry["status"], "started")
        self.assertIsNone(entry["result_ref"])


if __name__ == "__main__":
    unittest.main()