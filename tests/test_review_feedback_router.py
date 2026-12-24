import copy
import unittest

from scripts.review_feedback_router import Route, route_review


def feedback(**changes):
    value = {
        "decision": "accept",
        "extraction_faithful": True,
        "claim_requirements_complete": True,
        "summary": "Synthetic offline review fixture.",
        "criterion_reviews": [
            {"criterion_id": "c1", "rationale": "Test fixture"}
        ],
        "resolved_objections": [],
        "unresolved_objections": [],
    }

    value.update(changes)
    return value


class TestReviewFeedbackRouter(unittest.TestCase):

    def test_accept(self):
        self.assertEqual(
            route_review(feedback()).action,
            "accept"
        )

    def test_revision(self):
        self.assertEqual(
            route_review(
                feedback(decision="revise")
            ).action,
            "revise",
        )

    def test_retrieval(self):
        self.assertEqual(
            route_review(
                feedback(decision="needs_more_evidence")
            ).action,
            "retrieve",
        )

    def test_unfaithful_extraction_overrides_any_decision(self):
        for decision in ("accept", "revise", "needs_more_evidence"):
            with self.subTest(decision=decision):
                result = route_review(feedback(
                    decision=decision,
                    extraction_faithful=False
                ))

                self.assertEqual(
                    result,
                    Route("pause", "claim_extraction_unfaithful")
                )

    def test_incomplete_requirements_before_retrieval(self):
        result = route_review(feedback(
            decision="needs_more_evidence",
            claim_requirements_complete=False,
        ))

        self.assertEqual(
            result,
            Route("revise", "incomplete_claim_requirements")
        )

    def test_blocking_objections_prevent_acceptance(self):
        for severity in ("major", "critical"):
            with self.subTest(severity=severity):
                review = feedback(unresolved_objections=[
                    {
                        "severity": severity,
                        "problem": "Unresolved issue"
                    }
                ])

                self.assertEqual(
                    route_review(review).action,
                    "revise"
                )

    def test_minor_objection_is_not_blocking(self):
        review = feedback(unresolved_objections=[
            {
                "severity": "minor",
                "problem": "Formatting issue"
            }
        ])

        self.assertEqual(
            route_review(review).action,
            "accept"
        )

    def test_revision_budget_boundary(self):
        review = feedback(decision="revise")

        self.assertEqual(
            route_review(review, revisions_used=1).action,
            "revise"
        )

        self.assertEqual(
            route_review(review, revisions_used=2),
            Route("pause", "revision_budget_exhausted"),
        )

    def test_retrieval_budget_boundary(self):
        review = feedback(decision="needs_more_evidence")

        self.assertEqual(
            route_review(review, retrieval_rounds_used=1).action,
            "retrieve"
        )

        self.assertEqual(
            route_review(review, retrieval_rounds_used=2),
            Route("pause", "retrieval_budget_exhausted"),
        )

    def test_accept_at_exhausted_budgets(self):
        self.assertEqual(
            route_review(
                feedback(),
                revisions_used=2,
                retrieval_rounds_used=2
            ).action,
            "accept",
        )

    def test_disabled_revision_budget(self):
        self.assertEqual(
            route_review(
                feedback(decision="revise"),
                max_revisions=0
            ).action,
            "pause",
        )

    def test_invalid_feedback(self):
        for changes in (
            {"decision": "unknown"},
            {"extraction_faithful": "false"},
            {"claim_requirements_complete": 1},
            {"unresolved_objections": None},
            {"unresolved_objections": [
                {"severity": "unknown", "problem": "x"}
            ]},
            {"unresolved_objections": [
                {"severity": "major", "problem": " "}
            ]},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    route_review(feedback(**changes))

    def test_invalid_budget(self):
        for value in (-1, True, 1.5, None):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    route_review(
                        feedback(),
                        revisions_used=value
                    )

    def test_input_not_mutated_and_result_reproducible(self):
        review = feedback(decision="needs_more_evidence")
        original = copy.deepcopy(review)

        first = route_review(review)

        self.assertEqual(first, route_review(review))
        self.assertEqual(review, original)


if __name__ == "__main__":
    unittest.main()