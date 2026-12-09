# Scientific Revision v5 — evidence-aware verifier correction

**Purpose:** Produce a new, source-grounded, **unapproved** assessment candidate from the successful three-source verification output and the independent second model's critical review. Preserve original source texts, original output directories, research provenance, and the adjudication approval boundary.

This is an incremental repository-local research workflow. It does **not** replace the scientific verifier or automatically revise the main production orchestrator. It uses the existing `scripts/local_quote_backend.py`, `scripts/verification_schemas.py`, and `scripts/adjudicate_batch.py`. No new dependencies are installed. The only model endpoint used is local Ollama `http://127.0.0.1:11434` with `qwen3:4b` by default. This version has **not** been run on your Mac's real abstracts yet.

## What changes

| Previous behavior | New workflow |
| --- | --- |
| Model summarizes three papers directly into claim criteria, possibly omitting narrower positive endpoints | Explicit **per-PMID evidence ledger** with measured endpoint, context, timing, outcome relation, quotation IDs, and limitations |
| Valid JSON / quoted sources can still support wrong inferences | Checks source hashes, original anchors, full source coverage, criterion identity, complete sentence rationales, and lexical contradiction risks |
| Reviewer can flag issues while saying `no_material_concerns_detected` | Contradiction is retained as an input defect; review findings are treated as objections, not scientific truth |
| Missing timing/universality gets collapsed into `insufficient_evidence` | Generates separately flagged **proposed targeted retrieval intents** with criterion IDs |
| A follow-up model might accidentally appear approved | All revised outputs remain `workflow_status=incomplete`, `review.decision=revise`, `adjudication_allowed=false`; existing adjudicator must reject them |

## Expected files

- `scientific_revision_v5/contracts.py` — provenance and citation contracts, schema, conservative risk warnings.
- `scientific_revision_v5/revise_existing_draft.py` — local Ollama CLI, immutable source read, new isolated output, future retrieval proposal.
- `scientific_revision_v5/tests/test_v5.py` — offline synthetic unit and CLI integration tests, no model/network.

## Run, one step at a time

From your **repository root**:

```bash
python -m unittest discover -s scientific_revision_v5/tests -v
```

Dry-run the successful three-source claim (does not create files or make model calls):

```bash
python scientific_revision_v5/revise_existing_draft.py \
  --verification-dir data/processed/verification-tests/fitness-02-c001-coverage-v2 \
  --review-dir data/processed/verification-tests/fitness-02-c001-quality-v3 \
  --out-dir data/processed/verification-tests/fitness-02-c001-revision-v5 \
  --dry-run
```

If source coverage, hashes and token budget pass, perform **one local model revision** by repeating without `--dry-run`. This call may use a larger Ollama context (`--num-ctx 12288`) than the original (`8192`), and the estimated fit is not a guarantee that it will complete on your machine. To change the context/output limits, specify `--num-ctx` and `--output-tokens`. Failed or partial output leaves no `assessment-draft.json` and does not touch any previous run. Use a fresh output directory on reruns.

A successful revision creates **new** files under the specified output directory:

- `assessment-draft.json` — new *unapproved* revised assessment; still no verdict.
- `source-selection.json` — byte-equivalent copy of original selection for later reviewers.
- `evidence-ledger.json` — proposed source-level findings and anchor quotations.
- `retrieval-plan.json` — targeted retrieval suggestions, not executed queries/results.
- `revision-audit.json` — input defects, changed criteria, audit warnings, trace hashes, adjudication disabled.
- `revision-model-response.json` and `binding.json` — model trace and run binding.

## Evidence interpretation example

PMID:41666573 reports improved femoral blood flow under a specified stretching intervention/population. That does **not** establish a unique benefit from stretching immediately after waking, or the universal advice "always". PMID:38028788 studies blood-pressure outcomes (not direct blood-flow measurements). PMID:38918221 studies sleep outcomes and proposes a circulation mechanism, which should not be treated as direct circulation evidence.

**No expert assessment is implied by the revision.** The next milestone is to test the model's actual revised candidate, perform a fresh separate scientific review, and evaluate on independently labeled unseen claims. Retrieval intents can then be mapped to the existing adaptive query planner; they are not yet executed by this command.

## Limitations

Quotation matching proves only that text exists in the supplied abstract, not that it scientifically supports the model's interpretation. The simple risk checks are deliberately conservative and can miss errors or flag correct statements. The second review used the same local model and is not an independent medical expert assessment. The four final verdicts (`supported`, `refuted`, `misleading`, `insufficient_evidence`) remain defined by the existing adjudicator; this package emits **none** of them. The complete benchmark folder stays untouched. Do not commit raw videos, large processed data, transcripts or secrets.
