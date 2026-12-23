# Scientific Revision v5.1 — evidence-aware verifier correction and replay

Produces a source-grounded, **unapproved** assessment candidate from a verification draft and a separate critical review. It preserves the original source texts and run history. The critical review supplies objections for appraisal and does not represent independent expert review.

This workflow uses the existing quote anchoring, verifier schema, and adjudication gate. A fresh model call uses local Ollama at `http://127.0.0.1:11434` with `qwen3:4b` by default. A saved response can be replayed offline.

## What changes

| Previous behavior | New workflow |
| --- | --- |
| Model summarizes three papers directly into claim criteria, possibly omitting narrower positive endpoints | Explicit **per-PMID evidence ledger** with measured endpoint, context, timing, outcome relation, quotation IDs, and limitations |
| Valid JSON and exact quotations can carry wrong inferences | Checks source and criterion identities, flags quoted findings supported only by introductory text, and calls attention to unanchored durations and quantified vascular results labeled as mechanisms |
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

## Replay a saved response

Pass `--replay-run /path/to/failed-v5-run` with the original verification and
review directories and a fresh `--out-dir`. Replay verifies the prior binding
and copies the saved response byte for byte. Complete reported findings can
omit final punctuation. Appraisal warnings in `revision-audit.json` identify
passages for source review.

After inspecting the abstracts, optionally pass `--correction-file /path/to/correction.json`
in another fresh run. The JSON object contains `original_response_sha256`
(the SHA-256 of the saved `revision-model-response.json` bytes), `author`,
`reason`, and `candidate` (a complete replacement for the decoded
`message.content` object). Retain the source and criterion IDs and cite
original quote anchors. The run records the correction separately from the
original response and validates the replacement against the same source,
criterion, and review gates. The resulting draft still requires scientific
review before adjudication.

## Evidence interpretation example

PMID:41666573 reports improved femoral blood flow under a specified stretching intervention/population. That does **not** establish a unique benefit from stretching immediately after waking, or the universal advice "always". PMID:38028788 studies blood-pressure outcomes (not direct blood-flow measurements). PMID:38918221 studies sleep outcomes and proposes a circulation mechanism, which should not be treated as direct circulation evidence.

**No expert assessment is implied by the revision.** Inspect the actual revised candidate, perform a fresh scientific review, and evaluate on independently labeled unseen claims.

## Run one targeted PubMed follow-up

For a successful revision that requests `targeted_retrieval`, map one or two
of its criterion gaps to a JSON search specification. The exposure and outcome
anchors must come from the unchanged claim. Supply neutral synonyms for the
same concepts. For a timing, population, or comparator gap, use a context
phrase present in both the claim and the targeted criterion. This example
uses `C2` for the timing gap. Use the ID from your own `retrieval-plan.json`.

```json
{
  "exposure": "stretch your body",
  "outcome": "circulation",
  "targets": [
    {
      "criterion_id": "C2",
      "gap_type": "timing",
      "context": "after waking up",
      "exposure_terms": ["stretching"],
      "outcome_terms": ["blood flow"],
      "context_terms": ["upon waking"]
    }
  ]
}
```

From the repository root, validate the plan offline first. Replace the example
paths with the revision, search specification, and prior evidence artifacts for
the same claim. Repeat `--prior-evidence` for each available earlier round.

```bash
python scripts/retrieve_evidence_gaps.py \
  --revision-dir /path/to/revision \
  --claims-file data/processed/claims/fitness-02.json \
  --search-spec /path/to/search-spec.json \
  --prior-evidence /path/to/evidence-input.json \
  --dry-run
```

For live retrieval, set `NCBI_EMAIL` to your PubMed contact email and replace
`--dry-run` with `--out-dir /path/to/new-round`. The command caps the round
at two searches with up to 20 results each. Rerun with the same arguments to
resume from the checkpoint. The output `evidence-input.json` contains new
candidates for relevance screening, and `state.json` records query targets,
hashes, and PubMed request history. This command runs one round. Ranking,
screening, and renewed verification still need to be coordinated separately.

## Limitations

Quotation matching proves only that text exists in the supplied abstract, not that it scientifically supports the model's interpretation. The simple risk checks are deliberately conservative and can miss errors or flag correct statements. The second review used the same local model and is not an independent medical expert assessment. The four final verdicts (`supported`, `refuted`, `misleading`, `insufficient_evidence`) remain defined by the existing adjudicator; this package emits **none** of them. The complete benchmark folder stays untouched. Do not commit raw videos, large processed data, transcripts or secrets.
