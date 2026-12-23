"""Integration checks using synthetic revision and PubMed fixtures."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from test_v5 import candidate, fixture

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from retrieve_evidence_gaps import execute_round, prepare_round
from prepare_claim_sources import load_jobs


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
