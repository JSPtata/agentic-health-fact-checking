# Ollama verification upgrade — isolated, evidence-preserving

This kit patches ONLY the local `scripts/prepare_assessment_draft.py` and adds a single-claim verifier. It does not overwrite any saved benchmarking data or push to GitHub.

## Changes

- Concise evidence-grounded prompt that still requires actual study design, population, intervention/comparator, outcomes, results, limitations, quotation IDs, claim requirements, and evidence gaps.
- JSON Schema `maxLength` bounds on descriptive fields; source abstracts are **never truncated**.
- Adaptive local retry maximum reduced from 4096 to 2048 generated tokens. First local attempt remains at 1536 tokens. The existing 240s request timeout remains unchanged.
- Logs model response metrics even when JSON is incomplete.
- Isolated Ollama-only single-claim test using an existing screening snapshot. No retrieval, reranking, screening, claim extraction, adjudication or Gemini API requests.

## Install in the repository

Extract the zip so the `verification_upgrade/` directory is directly under your repository root. From repository root:

```bash
python verification_upgrade/apply_upgrade.py --check
python verification_upgrade/apply_upgrade.py
python -m py_compile scripts/prepare_assessment_draft.py
```

The patch script preserves a **timestamped copy** of the previous script and refuses to patch if known code structures have changed. It is safe to rerun (idempotent).

## Check and run single-claim test

```bash
python verification_upgrade/run_isolated_verification.py \
  --snapshot data/processed/video-runs/fitness-02-benchmark-v1/claims/b577b0c18f5f7f9b/screening-snapshot.json \
  --out-dir data/processed/verification-tests/fitness-02-c001-compact-v1 \
  --source-limit 1 \
  --dry-run
```

After the dry run succeeds, remove `--dry-run` to make **one** Ollama attempt. It may still take minutes on CPU. Run the same command again only if the first attempt failed and you choose to consume the remaining allowed verification attempt. The saved test state keeps the two-attempt limit.

**Important:** Do not rerun the previous 7-claim benchmark with the changed script: it may reject previously bound verification state hashes. Existing files are not modified by this kit. Use the fresh test directory above for evaluation.

## Scientific limitations

The results are **unreviewed model drafts**, not clinical advice or validated truth verdicts. Schema length bounds may cause a model to omit nuance or generate invalid text. Check study design, effect sizes, citations, sources excluded from the selected subset, and each criterion's scientific interpretation before accepting any claim result.

If the test still fails, inspect `state.json` and the saved `responses/*.json` in the new verification folder. The logged `VERIFICATION_METRICS` line exposes output count and stop reason. Do not automatically increase retries or use Gemini.
