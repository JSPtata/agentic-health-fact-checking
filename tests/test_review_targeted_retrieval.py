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

import retrieve_evidence_gaps as gaps

from adjudicate_batch import decide
from review_retrieval import prepare_targeted_request
from run_video import Runner, fixed, read
from test_review_revision import fixture


class TestReviewTargetedRetrieval(unittest.TestCase):

    def setUp(self):

        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

        (
            self.draft,
            self.provenance,
            self.feedback,
            _
        ) = fixture()

        self.claim = {
            **self.draft["claim"],
            "exposure": "Fixture intervention",
            "outcome": "outcome",
            "context": None,
        }

        self.feedback["raw_review"]["decision"] = (
            "needs_more_evidence"
        )

        self.feedback_path = fixed(
            self.folder / "feedback.json",
            self.feedback
        )

        source = self.draft["sources"]["PMID:1"]

        self.prior = self.folder / "initial-evidence.json"

        self.history = {
            "claims": [{
                **self.claim,
                "evidence": [{
                    "pmid": "1",
                    "abstract": source["text"],
                    "abstract_sha256": source["text_sha256"],
                }]
            }],
            "searches": [{
                "query": "previous search",
                "returned_pmids": ["1", "42"]
            }],
        }

        self.prior.write_text(json.dumps(self.history))

        self.plan = {
            "targets": [{
                "criterion_id": "C1",
                "gap_type": "endpoint",
                "context": None,
                "exposure_terms": ["experimental intervention"],
                "outcome_terms": ["measured outcome"],
                "context_terms": [],
            }]
        }

    def prepare(self):

        return prepare_targeted_request(
            self.claim,
            self.draft,
            self.provenance,
            self.feedback,
            [self.prior],
            decide
        )

    def test_query_grounds_claim_and_excludes_prior_returned_pmids(self):

        original = deepcopy(self.claim)

        _, _, validate = self.prepare()

        binding = validate(self.plan)

        self.assertEqual(
            binding["excluded_pmids"],
            ["1", "42"]
        )

        self.assertEqual(binding["results_per_query"], 20)
        self.assertEqual(len(binding["queries"]), 1)

        query = binding["queries"][0]

        self.assertIn(
            '"Fixture intervention"[tiab]',
            query["query"]
        )

        self.assertEqual(
            query["targets"][0]["criterion_id"],
            "C1"
        )

        self.assertEqual(
            query["targets"][0]["gap"],
            "Check uncertainty."
        )

        self.assertEqual(self.claim, original)

    def test_previous_query_is_not_repeated(self):

        _, _, validate = self.prepare()

        query = validate(self.plan)["queries"][0]["query"]

        self.history["searches"].append({
            "query": query.upper(),
            "returned_pmids": ["99"]
        })

        self.prior.write_text(json.dumps(self.history))

        _, _, validate = self.prepare()

        binding = validate(self.plan)

        self.assertEqual(binding["queries"], [])
        self.assertIn("99", binding["excluded_pmids"])

    def test_invalid_or_duplicate_criterion_rejected(self):

        _, _, validate = self.prepare()

        for value in (
            {"targets": [{
                **self.plan["targets"][0],
                "criterion_id": "unknown"
            }]},
            {"targets": self.plan["targets"] * 2},
        ):
            with self.assertRaises(ValueError):
                validate(value)

    def test_invented_context_rejected(self):

        _, _, validate = self.prepare()

        value = deepcopy(self.plan)

        value["targets"][0].update(
            gap_type="timing",
            context="after waking"
        )

        with self.assertRaisesRegex(ValueError, "context"):
            validate(value)

    def test_query_syntax_in_model_term_rejected(self):

        _, _, validate = self.prepare()

        value = deepcopy(self.plan)

        value["targets"][0]["outcome_terms"] = [
            "outcome[tiab]"
        ]

        with self.assertRaises(ValueError):
            validate(value)

    def test_wrong_prior_claim_rejected(self):

        self.history["claims"][0]["claim_id"] = (
            "another-claim"
        )

        self.prior.write_text(json.dumps(self.history))

        with self.assertRaisesRegex(
            ValueError, "different claim"
        ):
            self.prepare()

    def test_stale_review_rejected(self):

        self.feedback["draft_assessment_sha256"] = "f" * 64

        with self.assertRaisesRegex(
            ValueError, "binding mismatch"
        ):
            self.prepare()

    def runner(self, allow_model=True):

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
                "content": json.dumps(self.plan)
            },
        }))

        if not allow_model:
            runner.ex.request.side_effect = AssertionError(
                "Unexpected model call"
            )

        return runner

    def test_targeted_round_replays_without_new_model_or_pubmed_calls(self):

        # Synthetic software-test candidate, not a real paper.
        def collect(
            api, queries, *,
            results_per_query, exclude_pmids
        ):

            self.assertEqual(results_per_query, 20)

            self.assertEqual(
                set(exclude_pmids),
                {"1", "42"}
            )

            searches = [
                {
                    "query": q,
                    "returned_pmids": ["1", "777"]
                }
                for q in queries
            ]

            return searches, set(), {"1", "777"}, {
                "777": {
                    "pmid": "777",
                    "kind": "pubmed_abstract",
                    "title": "Synthetic test candidate",
                    "text": "Synthetic candidate abstract for testing only."
                }
            }

        with patch.dict(os.environ, {
            "NCBI_EMAIL": "fixture@example.invalid",
            "HEALTH_MODEL_BACKEND": "ollama",
        }), patch.object(
            gaps,
            "collect",
            side_effect=collect
        ) as tool:

            first = self.runner()

            result, path = first.retrieve_targeted(
                self.claim,
                self.draft,
                self.provenance,
                self.feedback_path,
                [self.prior]
            )

            self.assertEqual(
                result["status"],
                "awaiting_relevance_screening"
            )

            self.assertFalse(result["adjudication_allowed"])

            self.assertEqual(
                first.ex.request.call_count,
                1
            )

            resumed = self.runner(allow_model=False)

            again, same_path = resumed.retrieve_targeted(
                self.claim,
                self.draft,
                self.provenance,
                self.feedback_path,
                [self.prior]
            )

            self.assertEqual(result, again)
            self.assertEqual(path, same_path)

            resumed.ex.request.assert_not_called()

            self.assertEqual(tool.call_count, 1)

            self.assertEqual(
                read(path)["claims"][0]["evidence"][0]["pmid"],
                "777"
            )

            actions = resumed.review_journal(
                "fixture-c1"
            ).actions

            self.assertEqual(len(actions), 1)
            self.assertEqual(actions[0]["status"], "started")


if __name__ == "__main__":
    unittest.main()



    q