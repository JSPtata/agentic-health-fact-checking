"""Regression for unsupported brisk pace and a misreported systolic change."""
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from prepare_assessment_draft import (
    bounded_request, bounded_snapshot_draft, claim_requirements, decode_bounded, sha,
)


class VerifierEvidenceValidationTests(unittest.TestCase):
    def test_replay_errors_block_draft_and_corrected_assessment_is_saved_for_review(self):
        claim = {
            "claim_id": "bp-control",
            "claim_text": "Regular brisk walking lowers systolic blood pressure in adults with hypertension.",
            "outcome": "systolic blood pressure",
            "context": "adults with hypertension",
        }
        abstract = (
            "Adults with hypertension increased walking by 3000 steps a day. "
            "After 20 weeks, systolic (137 ± 10 to 130 ± 11 mm Hg, p < 0.001) improved."
        )
        card = {
            "source_id": "example",
            "source": {"text": abstract, "metadata": {
                "pmid": "37623330", "title": "Walking intervention",
                "abstract_sha256": sha(abstract.encode()),
            }},
        }
        _, _, refs, aliases = bounded_request(claim, [card], 1)
        quote_id = next(iter(refs))
        value = {
            "facts": {"D1": {
                "design": "Single-arm pilot", "population": "Adults with hypertension",
                "intervention_comparator": "Additional daily steps",
                "outcomes": "Systolic BP", "results": "137 to 130 mmHg",
                "limitations": "No control group", "quote_ids": [quote_id],
            }},
            "criteria": [
                {"requirement_id": req["requirement_id"], "conclusion": "supported",
                 "applicability": "direct", "evidence_strength": "limited",
                 "rationale": "The group increased its daily steps.", "quote_ids": [quote_id]}
                for req in claim_requirements(claim)
            ],
            "summary": "D1: 6.0 mmHg decrease.",
            "evidence_gaps": [],
        }
        with self.assertRaisesRegex(ValueError, "C3 needs an explicit pace.*137 to 130"):
            decode_bounded(value, claim, refs, aliases, "Test only")

        original = deepcopy(value)
        value["criteria"][0]["conclusion"] = "insufficient_evidence"
        value["criteria"][2]["conclusion"] = "insufficient_evidence"
        value["summary"] = "D1: 7 mmHg decrease."
        draft, _ = decode_bounded(value, claim, refs, aliases, "Test only")
        self.assertIsNone(draft["proposed_verdict"])
        self.assertEqual(draft["workflow_status"], "incomplete")

        url = "https://pubmed.ncbi.nlm.nih.gov/37623330/"
        sid = "S" + sha((url + "\n" + abstract).encode())[:16]
        card["source_id"] = sid
        card["status"] = "test_fixture"
        card["source"]["metadata"].update(url=url, id=sid, text_sha256=sha(abstract.encode()))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            snapshot = root / "snapshot.json"
            snapshot.write_text(json.dumps({
                "schema_version": "checkpoint-screening-review-v1",
                "recorded_events": [],
                "claims": [{"claim": claim, "sources": [card]}],
            }))
            settings = {"model": "test", "model_digest": "fixture",
                        "source_limit": 1, "remaining": [2]}

            def mock_response(response):
                return io.StringIO(json.dumps({
                    "done": True, "done_reason": "stop", "prompt_eval_count": 1600,
                    "message": {"content": json.dumps(response)},
                }))

            out = root / "verification"
            with patch("gemini_backend.open_chat", side_effect=[
                mock_response(original), mock_response(value),
            ]) as chat:
                first = bounded_snapshot_draft(snapshot, claim, out, settings)
                self.assertEqual(first["status"], "verification_request_failed")
                self.assertFalse((out / "assessment-draft.json").exists())
                second = bounded_snapshot_draft(snapshot, claim, out, settings)
                self.assertEqual(second["status"], "draft_requires_review")

            first_prompt, retry_prompt = [
                call.args[0]["messages"][0]["content"] for call in chat.call_args_list
            ]
            self.assertTrue(retry_prompt.startswith(first_prompt))
            self.assertIn(first["error"], retry_prompt[len(first_prompt):])
            self.assertEqual(settings["remaining"], [0])
