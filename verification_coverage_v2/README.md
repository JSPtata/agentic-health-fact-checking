# Verification evidence coverage v2 — local Ollama

This kit is for the **already-installed** compact verification v1 in `agentic-health-fact-checking`.
It adds explicit provisional-screen bypass, event-timing verification, safer context budgeting,
and transparent source-selection coverage. It does **not** access PubMed or Gemini, rerun
screening, or automatically approve a medical claim.

## Why `--source-limit 3` selected only 1/3

`bounded_request` treats the limit as a maximum. It skips cards labelled `likely_unrelated`
and compares UTF-8 *bytes* with an Ollama *token* context limit. Those are distinct causes
that should not be silently confused. The previous output alone cannot tell us which
reason excluded the remaining two cards.

## Changes

1. Existing production default still respects the preliminary screening label.
   A **new explicit** `--include-screened-out` mode treats labels as hypotheses,
   not proof; it passes all supplied abstracts to the selection algorithm.
2. `--require-all` verifies **before any model call** that every source is included.
   Otherwise it aborts. No claim of complete evidence coverage is made if one is missing.
3. Adds an `event_timing` criterion for phrases such as **after waking up**, **before bed**,
   and **before meals**, in addition to the complete-claim and generality checks.
4. Replaces a byte-versus-token bug with a conservative **estimated** token budget:
   `ceil((UTF-8 prompt + schema bytes)/2.5) + 256` estimated input tokens, plus the original
   output allowance and safety margin. This is a heuristic, **not the actual Qwen tokenizer**.
   Inspect reported `prompt_eval_count` after inference; this cannot absolutely exclude
   server-side truncation.
5. Binds audit policy into hash-based state and records selection coverage. Never
   truncates abstracts or edits original source labels.
6. Adds a separate **read-only warning audit** for incomplete rationales, missing event
   criteria and possible overbroad negative evidence gaps. This is not clinical validation.

## Install

Unzip the package in the repo root, so `verification_coverage_v2/` is at the top level.
Run from repository root, with your existing Python environment:

```bash
python verification_coverage_v2/test_upgrade.py
python verification_coverage_v2/apply_upgrade.py --check
python verification_coverage_v2/apply_upgrade.py
```

The patcher is idempotent, creates a timestamped backup, and rejects source drift.
It only updates `scripts/prepare_assessment_draft.py`. The prior `verification_upgrade/`
scripts are retained unchanged.

## Safe first test (no model calls)

```bash
python verification_coverage_v2/run_coverage_verification.py \
  --snapshot data/processed/video-runs/fitness-02-benchmark-v1/claims/b577b0c18f5f7f9b/screening-snapshot.json \
  --out-dir data/processed/verification-tests/fitness-02-c001-coverage-v2 \
  --source-limit 3 --include-screened-out --require-all --dry-run
```

Check `SELECTED_ABSTRACTS: 3 / 3` and `STATUS: dry_run_ok`. If it says
`coverage_incomplete`, **do not infer 3-source verification succeeded**. Source
batching with independently reviewed synthesis, or safely increasing `num_ctx`, is
required. Avoid changing the context estimate to force more inputs into the model.

## Real Ollama test (only after successful dry-run)

Repeat the command without `--dry-run`. It will use a fresh hash-bound folder
and **one** new Ollama model call. It does not touch the original benchmark, old
verification results, evidence files, retrieval or screening.

Then run:

```bash
python verification_coverage_v2/audit_draft.py \
  --draft data/processed/verification-tests/fitness-02-c001-coverage-v2/assessment-draft.json
```

Inspect the actual assessment before independent review/adjudication. The audit merely
flags potential contradictions; it does not validate clinical truth.

## Limitations

- All three screened sources may still be insufficient to establish a general clinical claim.
- Byte-to-token estimation is English-specific and cannot guarantee perfect Qwen context accounting.
- A syntactically valid JSON draft is not a scientifically valid verified assessment.
- Event-timing detection is conservative and cannot identify all possible natural-language timing claims.
- An unchanged success with fewer abstracts **does not** constitute an all-source comparison.
- Use a **new output directory** because the script hash changes; do not resume old
  benchmark or v1 test folders with the upgraded code.
