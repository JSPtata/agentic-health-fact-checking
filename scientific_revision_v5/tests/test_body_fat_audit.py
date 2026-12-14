"""Check that a shortlist replay uses the exact evidence snapshot supplied."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_body_fat_evidence import audit


class BodyFatAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pilot = ROOT / "data/processed/claim-contract-pilot-v1/claims"
        cls.ranking = next(pilot.glob("*/ranking/ranking-summary.json"))
        cls.evidence = cls.ranking.parent.parent / "retrieval/evidence-input.json"

    def test_ranked_replay_keeps_budget_and_reports_trial_promotion(self):
        result = audit(self.evidence, self.ranking, relocated=True)
        self.assertEqual(result["usable_abstracts"], 45)
        replay = result["shortlist_replay"]
        before, after = replay["semantic_baseline"], replay["outcome_aware"]
        self.assertEqual(len(before), len(after))
        self.assertFalse(any(row["numerical_cue"] for row in before))
        self.assertEqual(after[-1]["pmid"], "25178568")
        self.assertTrue(after[-1]["numerical_cue"])

    def test_ranked_replay_rejects_different_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            other = Path(directory) / "evidence.json"
            data = json.loads(self.evidence.read_bytes())
            data["searches"] = []
            other.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "different snapshots"):
                audit(other, self.ranking, relocated=True)
