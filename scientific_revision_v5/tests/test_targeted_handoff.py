import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_v5 import anchors, candidate, fixture
from contracts import build_request, decode_revision

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from screen_evidence_gaps import compile_report, load_round
from verification_schemas import assessment_hash, sha


def write(path, value):
    path.write_text(json.dumps(value))
    return path


class TargetedHandoffTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        draft, _, _, reviewer = fixture()
        _, _, refs = build_request(draft, reviewer, anchors)
        revised, _, _, _ = decode_revision(candidate(draft), draft, refs)
        revised["review"]["assessment_sha256"] = assessment_hash(revised)
        self.prior = write(self.root / "assessment.json", revised)
        self.claim = {
            **draft["claim"],
            "exposure": "stretch your body", "outcome": "circulation", "context": "after waking up",
        }
        self.worklist = write(self.root / "worklist.json", {"claims": [{
            "claim_id": self.claim["claim_id"], "claim": self.claim,
            "status": "verification_pending",
        }]})
        abstract = "Synthetic abstract used to exercise checkpoint routing."
        self.evidence = write(self.root / "evidence-input.json", {
            "claims": [{**self.claim, "evidence": [{
                "pmid": "123", "title": "Synthetic candidate", "kind": "pubmed_abstract",
                "abstract": abstract, "abstract_sha256": sha(abstract.encode()),
                "abstract_available": True,
            }]}],
            "searches": [{"returned_pmids": ["123"], "targets": [{
                "criterion_id": "C2", "criterion_wording": draft["criteria"][1]["wording"],
                "gap_type": "timing", "gap": "Timing-specific vascular outcome",
            }]}],
        })
        self.notes = self.root / "notes.json"
        self.report = self.root / "targeted-screening.json"
        self.manifest = write(self.root / "handoff.json", {
            "evidence": self.evidence.name, "notes": self.notes.name,
            "screening": self.report.name, "assessment": self.prior.name,
        })
        self.output = self.root / "workflow"

    def screen(self, timing):
        notes = write(self.notes, {
            "evidence_sha256": sha(self.evidence.read_bytes()),
            "reviewer": "Synthetic test", "method": "assisted",
            "decisions": [{"criterion_id": "C2", "pmid": "123", "assessment": {
                "exposure": {"match": "match", "quote_ids": ["Q1"]},
                "outcome": {"match": "match", "quote_ids": ["Q1"]},
                "context": {"match": timing, "quote_ids": ["Q1"]},
                "needs_scope_clarification": False, "reason": "Synthetic screening fixture.",
                "gaps": [],
            }}],
        })
        raw = self.evidence.read_bytes()
        write(self.report, compile_report(raw, notes.read_bytes(), load_round(raw)))

    def invoke(self, *extra):
        return subprocess.run([
            sys.executable, str(ROOT / "scripts/claim_workflow.py"),
            "--worklist", str(self.worklist), "--targeted-handoff", str(self.manifest),
            "--run-dir", str(self.output), *extra,
        ], cwd=self.root, capture_output=True, text=True, timeout=20)

    def summary(self):
        return json.loads((self.output / "workflow-summary.json").read_bytes())["claims"][0]

    def appraisal_notes(self, bundle_path):
        bundle = json.loads(bundle_path.read_bytes())
        prior = json.loads(self.prior.read_bytes())
        criteria = prior["criteria"]
        for criterion in criteria:
            for cite in criterion["citations"]:
                cite["pmid"] = cite.pop("source_id").removeprefix("PMID:")
        return {
            "bundle_sha256": sha(bundle_path.read_bytes()),
            "claim_id": self.claim["claim_id"],
            "claim_text_sha256": sha(self.claim["claim_text"].encode()),
            "reviewer": "Synthetic test",
            "source_reviews": {
                pmid: {"abstract_sha256": article["abstract_sha256"], "rationale": "Test appraisal."}
                for pmid, article in bundle["articles"].items()
            },
            "criteria": criteria,
            "summary": prior["summary"], "evidence_gaps": prior["evidence_gaps"],
        }

    def test_no_direct_match_checkpoints_unresolved_criterion_once(self):
        self.screen("partial")
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        row = self.summary()
        self.assertEqual(row["status"], "targeted_criterion_review_required")
        self.assertEqual(row["targeted_screening"]["unresolved_criteria"], ["C2"])
        self.assertIsNone(row["verdict"])
        self.assertIsNone(row["verification"])
        self.assertEqual(row["submissions"], 0)
        self.assertEqual([item["action"] for item in row["history"]], ["targeted_screening_recorded"])
        repeat = self.invoke()
        self.assertEqual(repeat.returncode, 0, repeat.stdout + repeat.stderr)
        self.assertEqual(self.summary(), row)
        notes = write(self.root / "unsolicited-appraisal.json", {})
        result = self.invoke("--appraisal-notes", str(notes))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not waiting for targeted appraisal notes", result.stderr)

    def test_direct_candidate_pauses_and_resumes_into_an_unapproved_draft(self):
        self.screen("match")
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        row = self.summary()
        self.assertEqual(row["status"], "targeted_appraisal_required")
        self.assertTrue(row["interrupted"])
        self.assertIsNone(row["verdict"])
        self.assertEqual(row["targeted_screening"]["unresolved_criteria"], ["C2"])
        bundle_path = Path(row["targeted_screening"]["appraisal_bundle"]["path"])
        bundle = json.loads(bundle_path.read_bytes())
        self.assertEqual(set(bundle["articles"]), {"123", "38028788", "38918221", "41666573"})
        self.assertEqual(bundle["candidate_pmids_by_criterion"], {"C2": ["123"]})
        self.assertFalse(bundle["adjudication_allowed"])
        notes = write(self.root / "appraisal.json", self.appraisal_notes(bundle_path))
        appraised = self.invoke("--appraisal-notes", str(notes))
        self.assertEqual(appraised.returncode, 0, appraised.stdout + appraised.stderr)
        row = self.summary()
        self.assertEqual(row["status"], "targeted_draft_requires_review")
        self.assertFalse(row["interrupted"])
        self.assertIsNone(row["verdict"])
        self.assertEqual(row["submissions"], 0)
        draft = json.loads(Path(row["targeted_appraisal"]["draft"]["path"]).read_bytes())
        self.assertEqual(draft["workflow_status"], "incomplete")
        self.assertEqual(draft["review"]["decision"], "revise")
        self.assertIsNone(draft["proposed_verdict"])
        self.assertEqual(set(draft["sources"]), {"PMID:" + pmid for pmid in bundle["articles"]})
        repeat = self.invoke("--appraisal-notes", str(notes))
        self.assertEqual(repeat.returncode, 0, repeat.stdout + repeat.stderr)
        self.assertEqual(self.summary(), row)

    def test_invalid_notes_leave_the_appraisal_checkpoint_available(self):
        self.screen("match")
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        row = self.summary()
        bundle = Path(row["targeted_screening"]["appraisal_bundle"]["path"])
        notes = self.appraisal_notes(bundle)
        path = self.root / "appraisal.json"
        for error in ("bundle", "criterion", "quote"):
            with self.subTest(error=error):
                invalid = json.loads(json.dumps(notes))
                if error == "bundle":
                    invalid["bundle_sha256"] = "0" * 64
                elif error == "criterion":
                    invalid["criteria"][1]["wording"] = "Different timing requirement"
                else:
                    invalid["criteria"][0]["citations"][0]["quote"] = "Synthetic missing quotation."
                write(path, invalid)
                result = self.invoke("--appraisal-notes", str(path))
                self.assertNotEqual(result.returncode, 0)
                self.assertRegex(result.stderr, "bundle hash|original claim criteria|absent quotation")
                self.assertEqual(self.summary(), row)
                self.assertFalse((self.output / "targeted-assessment-draft.json").exists())
        write(path, notes)
        result = self.invoke("--appraisal-notes", str(path))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_changed_screening_report_preserves_saved_checkpoint(self):
        self.screen("partial")
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        before = (self.output / "checkpoints.sqlite").read_bytes()
        report = json.loads(self.report.read_bytes())
        report["status"] = "reverification_candidates_available"
        write(self.report, report)
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Screening report does not match", result.stderr)
        self.assertEqual((self.output / "checkpoints.sqlite").read_bytes(), before)

    def test_changed_retrieval_evidence_is_rejected_before_creating_checkpoint(self):
        self.screen("partial")
        self.evidence.write_bytes(self.evidence.read_bytes() + b"\n")
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("exact retrieval evidence file", result.stderr)
        self.assertFalse((self.output / "checkpoints.sqlite").exists())

    def test_another_claim_worklist_is_rejected_before_creating_checkpoint(self):
        self.screen("partial")
        other = {**self.claim, "claim_id": "different-claim"}
        write(self.worklist, {"claims": [{"claim_id": other["claim_id"], "claim": other}]})
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Targeted screening claim differs from the worklist", result.stderr)
        self.assertFalse((self.output / "checkpoints.sqlite").exists())
