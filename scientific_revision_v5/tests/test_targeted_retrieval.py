"""Integration checks using synthetic revision and PubMed fixtures."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from test_v5 import candidate, fixture, digest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from retrieve_evidence_gaps import execute_round, prepare_round
from prepare_claim_sources import load_jobs
from verification_schemas import assessment_hash


def write(path, value):
    path.write_text(json.dumps(value))
    return path


class TargetedRetrievalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        draft, raw, selection, review = fixture()
        verification = self.root / "verification"
        reviewer = self.root / "review"
        verification.mkdir()
        reviewer.mkdir()
        (verification / "assessment-draft.json").write_bytes(raw)
        write(verification / "source-selection.json", selection)
        write(reviewer / "review-report.json", review)
        response = write(self.root / "response.json", candidate(draft))

        self.revision = self.root / "revision"
        result = subprocess.run([
            sys.executable, str(ROOT / "scientific_revision_v5/revise_existing_draft.py"),
            "--verification-dir", str(verification), "--review-dir", str(reviewer),
            "--out-dir", str(self.revision), "--offline-response", str(response),
        ], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        self.claim = {
            **draft["claim"], "exposure": "stretching your body",
            "outcome": "boost circulation", "context": "after waking up",
        }
        self.claims = write(self.root / "claims.json", {"claims": [self.claim]})
        self.spec_data = {
            "exposure": "stretch your body", "outcome": "circulation",
            "targets": [{
                "criterion_id": "C2", "gap_type": "timing", "context": "after waking up",
                "exposure_terms": ["stretching"], "outcome_terms": ["blood flow"],
                "context_terms": ["upon waking"],
            }],
        }
        self.spec = write(self.root / "search.json", self.spec_data)

    def prepare(self, *prior):
        return prepare_round(self.revision, self.claims, self.spec, prior)

    def prior(self, query):
        return write(self.root / "prior.json", {
            "claims": [{**self.claim, "evidence": [{"pmid": "42"}]}],
            "searches": [{"query": query, "returned_pmids": ["42"]}],
        })

    def test_links_focused_query_to_exact_gap_and_preserves_extracted_claim(self):
        claim, binding = self.prepare()
        row, = binding["queries"]
        self.assertEqual(claim, self.claim)
        self.assertIn('"stretching"[tiab]', row["query"])
        self.assertIn('"blood flow"[tiab]', row["query"])
        self.assertIn('AND ("after waking up"[tiab] OR "upon waking"[tiab])', row["query"])
        self.assertEqual(row["targets"][0]["criterion_id"], "C2")
        self.assertIn("41666573", binding["excluded_pmids"])

    def test_video_revision_cli_supplies_targeted_retrieval_and_checks_extraction(self):
        draft, raw, selection, _ = fixture()
        root = self.root / "video-run"
        cid = self.claim["claim_id"]
        claim_dir = root / "claims" / digest(cid.encode())[:16]
        verification = claim_dir / "verification"
        verification.mkdir(parents=True)
        (verification / "assessment-draft.json").write_bytes(raw)
        selection["sources"].append({"pmid": "42", "verification_scope": "not_assessed_in_this_draft"})
        write(verification / "source-selection.json", selection)
        write(root / "transcript.json", {"text": self.claim["claim_text"]})
        write(root / "claims-draft.json", {"claims": [self.claim]})
        snapshot = write(claim_dir / "screening-snapshot.json", {"claims": [{
            "claim": self.claim,
            "sources": [{"source": {"text": row["text"], "metadata": {"pmid": sid.split(":")[1]}}}
                        for sid, row in draft["sources"].items()],
        }]})
        write(verification / "provenance.json", {"assessment_sha256": assessment_hash(draft),
                                                  "snapshot_sha256": digest(snapshot.read_bytes())})
        review = {
            "decision": "needs_more_evidence", "extraction_faithful": True,
            "summary": "The waking-time comparison is untested.",
            "criterion_reviews": [{"criterion_id": row["criterion_id"], "rationale": row["rationale"]}
                                  for row in draft["criteria"]],
            "unresolved_objections": [{"severity": "major", "problem": "No study tests waking-time stretching."}],
        }
        state = {"calls": {"review/" + cid: {"output": review}}}
        state_path = write(root / "state.json", state)
        output = self.root / "video-revision"
        cmd = [sys.executable, str(ROOT / "scientific_revision_v5/revise_existing_draft.py"),
               "--from-run", str(root), "--claim-id", cid, "--out-dir", str(output)]

        review["extraction_faithful"] = False
        write(state_path, state)
        stopped = subprocess.run([*cmd, "--dry-run"], capture_output=True, text=True, timeout=15)
        self.assertNotEqual(stopped.returncode, 0)
        self.assertIn("Resolve claim extraction", stopped.stderr)
        self.assertFalse(output.exists())

        review["extraction_faithful"] = True
        old_state = write(state_path, state).read_bytes()
        dry = subprocess.run([*cmd, "--dry-run"], capture_output=True, text=True, timeout=15)
        self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
        self.assertFalse(output.exists())
        response = write(self.root / "video-response.json", candidate(draft))
        result = subprocess.run([*cmd, "--offline-response", str(response)], capture_output=True,
                                text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        claim, binding = prepare_round(output, root / "claims-draft.json", self.spec, [])
        self.assertEqual(claim, self.claim)
        self.assertEqual(binding["queries"][0]["targets"][0]["criterion_id"], "C2")
        self.assertEqual(state_path.read_bytes(), old_state)
        self.assertEqual((verification / "assessment-draft.json").read_bytes(), raw)
        saved = json.loads((output / "binding.json").read_bytes())
        self.assertEqual(saved["video_review_provenance"]["review_decision"], "needs_more_evidence")

    def test_rejects_unrequested_gap_and_invented_timing(self):
        target = self.spec_data["targets"][0]
        target["criterion_id"] = "C3"
        write(self.spec, self.spec_data)
        with self.assertRaisesRegex(ValueError, "No revision retrieval gap"):
            self.prepare()
        target.update(criterion_id="C2", context="after lunch")
        write(self.spec, self.spec_data)
        with self.assertRaisesRegex(ValueError, "criterion wording"):
            self.prepare()

    def test_repeated_query_stops_without_contacting_pubmed(self):
        _, initial = self.prepare()
        claim, binding = self.prepare(self.prior(initial["queries"][0]["query"]))
        with patch("diagnose_retrieval.requests.get") as request:
            result = execute_round(claim, binding, self.root / "round", None)
        request.assert_not_called()
        self.assertEqual(result["status"], "stopped_no_new_queries")

    def test_resume_deduplicates_candidates_and_reuses_cached_search(self):
        claim, binding = self.prepare(self.prior("earlier query"))
        output = self.root / "round"
        search = Mock(content=json.dumps({
            "esearchresult": {"idlist": ["41666573", "42", "123"], "count": "3"}
        }).encode())
        fetch = Mock(content=b"""<PubmedArticleSet><PubmedArticle><MedlineCitation>
            <PMID>123</PMID><Article><ArticleTitle>Synthetic candidate</ArticleTitle>
            <Abstract><AbstractText>Synthetic abstract used to test transport.</AbstractText></Abstract>
            </Article></MedlineCitation></PubmedArticle></PubmedArticleSet>""")

        with patch("diagnose_retrieval.requests.get", side_effect=[search, KeyboardInterrupt, fetch]) as request:
            with self.assertRaises(KeyboardInterrupt):
                execute_round(claim, binding, output, "test@example.test")
            result = execute_round(claim, binding, output, "test@example.test")
            self.assertEqual(execute_round(claim, binding, output, None), result)

        self.assertEqual(request.call_count, 3)
        params = [call.kwargs["params"] for call in request.call_args_list]
        self.assertEqual(params[0]["retmax"], 20)
        self.assertEqual([row["id"] for row in params[1:]], ["123", "123"])
        self.assertEqual(result["status"], "awaiting_relevance_screening")
        self.assertFalse(result["adjudication_allowed"])
        artifact = output / "evidence-input.json"
        evidence = json.loads(artifact.read_bytes())
        self.assertEqual([item["pmid"] for item in evidence["claims"][0]["evidence"]], ["123"])
        self.assertEqual(evidence["searches"][0]["targets"][0]["criterion_id"], "C2")
        worklist = json.dumps({"claims": [{
            "claim_id": self.claim["claim_id"],
            "claim": self.claim,
            "status": "verification_pending",
        }]})
        jobs = load_jobs(worklist, artifact.read_text())
        self.assertEqual(jobs[0]["pmids"], ["123"])
        artifact.write_text("{}")
        with self.assertRaisesRegex(ValueError, "Saved round evidence changed"):
            execute_round(claim, binding, output, None)

    def test_no_new_pmids_does_not_fetch_or_adjudicate(self):
        claim, binding = self.prepare()
        search = Mock(content=b'{"esearchresult":{"idlist":["41666573"]}}')
        with patch("diagnose_retrieval.requests.get", return_value=search) as request:
            result = execute_round(claim, binding, self.root / "round", "test@example.test")
        request.assert_called_once()
        self.assertEqual(result["status"], "stopped_no_new_pmids")
        self.assertFalse(result["adjudication_allowed"])

    def test_stale_revision_cannot_plan_searches(self):
        path = self.revision / "assessment-draft.json"
        draft = json.loads(path.read_bytes())
        draft["criteria"][1]["rationale"] = "Changed after recording the revision audit."
        write(path, draft)
        with self.assertRaisesRegex(ValueError, "matching unapproved revision"):
            self.prepare()
