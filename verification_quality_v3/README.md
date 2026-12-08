# Verification quality & reviewer v3 — claim/evidence calibration

This is the next upgrade for the successful `fitness-02-c001` three-abstract local Ollama draft. The previous result `draft_requires_review` is **expected**, not a runtime failure. The new missing work is a scientifically meaningful *second pass* and a hard boundary before adjudication. The v2 output used `3/3` abstracts, `1197` generated tokens, and `done_reason: stop`; no need to run verification again just to inspect it.

## Changes

- `quality_gate.py`: deterministic, read-only issue detection. Checks source-count consistency, traceable citations, clipped rationales, separate timing, too-broad statements of "no evidence", and applicability claims. These are **warnings, not truth labels**. Does not mutate source data or overwrite a verdict.
- `review_existing_draft.py`: reuses the **existing** `assessment-draft.json` and the full three source abstracts, independently asks Ollama for source- and criterion-level objections, validates it covered all sources and claim criteria, and writes a hash-bound **review-report.json** in a new directory. Reuses existing quotation anchors and checks the reviewer uses the correct original abstract for each source citation. Never calls Gemini. Importantly, a separate **same-model pass is not independent expert review** and cannot approve/adjudicate the claim.
- `apply_upgrade.py`: optional calibrated prompt improvement **for future** verification runs and citation gate for a model's supported/refuted/mixed criterion. Fails closed if the user's local v2 script differs; creates timestamped backup. **Applying this will invalidate hash-bound reuse of previous output folders but will not modify them.** The current v2 draft can be audited/reviewed without applying it.
- `test_upgrade.py`: offline tests, zero model calls.

## Recommended sequence (run one command at a time)

1. Extract `verification_quality_v3.zip` in repo root.
2. `python verification_quality_v3/test_upgrade.py`
3. Run **read-only dry run** against the existing draft, no model call:

```bash
python verification_quality_v3/review_existing_draft.py \
  --verification-dir data/processed/verification-tests/fitness-02-c001-coverage-v2 \
  --out-dir data/processed/verification-tests/fitness-02-c001-quality-v3 \
  --dry-run
```

4. After reviewing its warnings, remove `--dry-run` to make **one new local Ollama reviewer call**; it does not redo the original 98s verifier call. Use a new output folder if prior review artifacts exist.
5. **Optional future-run core patch**:

```bash
python verification_quality_v3/apply_upgrade.py --check
python verification_quality_v3/apply_upgrade.py
```

## Guardrails and limitations

- The evidence that a review reports improved femoral blood flow is **not** proof of the universal morning-stretching recommendation. The question is whether a conclusion wrongly denies *any* circulation evidence while distinguishing missing timing/generalizability evidence. Blood pressure, blood flow, and circulation are not interchangeable endpoints.
- An unrelated sleep review may propose circulation as a mechanism, not demonstrate direct circulatory change.
- Both `quality_gate.py` and the second-pass Qwen review can miss scientific errors or raise false alarms. Human/independent medical review remains required before final medical verdicts.
- The output's `adjudication_allowed` stays `false`; final 4-way decision logic is **not changed here**. Do not make verdicts from a second-model pass automatically.
- No online model, paid API, PubMed search, source screening or mutation of the benchmark or prior verification results occurs.
- For large evidence sets, use separate appraisal batches or a larger verified Ollama context. No source or citation is silently truncated.
