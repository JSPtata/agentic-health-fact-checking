# Verification Reconciliation v4 — read-only audit

This package **does not patch** the verifier or reviewer. It reconciles the existing v2 verification draft with the v3 reviewer report, identifies contradictions and risks, and writes a new separate report. No network calls, Ollama calls, or changes to earlier artifacts. The output is not an adjudication or expert medical review.

Run from repository root after extracting ZIP:

```bash
python verification_reconciliation_v4/test_reconcile.py
python verification_reconciliation_v4/reconcile.py \
 --verification-dir data/processed/verification-tests/fitness-02-c001-coverage-v2 \
 --review-dir data/processed/verification-tests/fitness-02-c001-quality-v3 \
 --out-dir data/processed/verification-tests/fitness-02-c001-reconciliation-v4
```

The flagged explanations need scientific/human review. In particular, the blood-flow observation reported in PMID:41666573 should be acknowledged, with a separate statement that post-waking timing and universal advice were not established. Do not edit or silently override source texts, quotes, criterion conclusions or file hashes.
