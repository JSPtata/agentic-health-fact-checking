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
- `source-selection.json` — assessed source selection for later reviewers.
- `evidence-ledger.json` — proposed source-level findings and anchor quotations.
- `retrieval-plan.json` — targeted retrieval suggestions, not executed queries/results.
- `revision-audit.json` — input defects, changed criteria, audit warnings, trace hashes, adjudication disabled.
- `revision-model-response.json` and `binding.json` — model trace and run binding.

## Revise directly from a video run

If `run_video.py --review-mode model` saved a `revise` or `needs_more_evidence`
decision for a faithful extraction, pass that run and claim ID directly. The
CLI reads the saved draft, screening snapshot, and critical review. It uses
the same revision engine as the separate verification/review-directory mode.

```bash
python scientific_revision_v5/revise_existing_draft.py \
  --from-run /path/to/video-run \
  --claim-id fitness-02-c001 \
  --out-dir /path/to/new-revision \
  --dry-run
```

Remove `--dry-run` for one local Ollama revision. If the result requests
`targeted_retrieval`, pass that output directory to `retrieve_evidence_gaps.py`
and use the video run's `claims-draft.json` as `--claims-file`. A run paused
before review needs to finish its critical review first. If that reviewer flags
an extraction error, fix the extracted claim before revising the assessment.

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
hashes, and PubMed request history.

## Record abstract screening for the targeted round

For a completed PubMed round, automatic screening evaluates each available
abstract against each criterion that retrieved it. This uses local Ollama
and saves provisional decisions for the existing appraisal handoff.

```bash
python scripts/screen_evidence_gaps.py \
  --evidence /path/to/round/evidence-input.json \
  --auto --max-new-calls 6 \
  --out-dir /path/to/new-screening-run
```

If the call budget runs out, rerun against the same output directory to resume
from `state.json`. When all available pairs have been screened, the directory
contains `screening-notes.json` with `method=model` and `targeted-screening.json`.
Use those two files in the checkpoint handoff below. Use a separate output
directory for human or assisted notes if any model decision needs correction.

### Screen with human or assisted notes

Print the review packet with the complete abstract anchors and a notes template.
Assess the intervention, measured outcome, and context for **each** criterion
that retrieved an available abstract.

```bash
python scripts/screen_evidence_gaps.py --evidence /path/to/round/evidence-input.json
```

Save the packet's `notes_template` as a separate JSON file. Keep its
`evidence_sha256`, fill in the reviewer and method (`human` or `assisted`), and
add one decision per criterion and PMID. A decision uses the shared relevance
screening schema. This example uses placeholder identifiers and quote IDs.

```json
{
  "criterion_id": "C2",
  "pmid": "123",
  "assessment": {
    "exposure": {"match": "match", "quote_ids": ["Q2"]},
    "outcome": {"match": "match", "quote_ids": ["Q3"]},
    "context": {"match": "partial", "quote_ids": ["Q2"]},
    "needs_scope_clarification": false,
    "reason": "The trial reports a morning intervention and vascular measurements.",
    "gaps": ["The abstract does not specify time since waking."]
  }
}
```

```bash
python scripts/screen_evidence_gaps.py \
  --evidence /path/to/round/evidence-input.json \
  --notes /path/to/screening-notes.json \
  --out-dir /path/to/new-screening-run
```

The report preserves each screen, the supporting quotations, the input hashes,
and the next action for each criterion. A directly matching abstract becomes a
candidate for appraisal alongside the prior evidence. Indirect or unrelated
abstracts with no direct match leave that criterion unresolved. An unavailable
abstract is recorded separately. This step stays at abstract-level relevance
and leaves scientific verification and adjudication to their existing steps.

## Checkpoint the screening handoff in LangGraph

Use a one-claim worklist with the exact claim object from the targeted evidence
file and no reviewed assessment attached. Create a JSON manifest next to the
files it names, or use absolute paths:

```json
{
  "evidence": "evidence-input.json",
  "notes": "screening-notes.json",
  "screening": "targeted-screening.json",
  "assessment": "assessment-draft.json"
}
```

The assessment is the earlier, unapproved assessment that supplied the targeted
criteria. Run the controller with a new output directory:

```bash
python scripts/claim_workflow.py \
  --worklist /path/to/one-claim-worklist.json \
  --targeted-handoff /path/to/handoff.json \
  --run-dir /path/to/new-workflow-run
```

The controller checks the report against the source abstracts and screening notes,
matches criterion IDs and wording against the earlier assessment, and saves the
decision in its SQLite checkpoint. With no candidates it records
`targeted_criterion_review_required`. With candidates it records
`targeted_appraisal_required` and exports `targeted-appraisal-bundle.json` with
the candidate and prior abstracts, then pauses for appraisal notes.

The notes use the same inputs as `prepare_assessment_draft.py --notes`:
`claim_id`, `claim_text_sha256`, `reviewer`, `source_reviews`, `criteria`,
`summary`, and `evidence_gaps`. Add `bundle_sha256` with the SHA-256 of the
exact `targeted-appraisal-bundle.json` file. Each source review supplies the
abstract hash and rationale. Preserve the bundle's criterion IDs, wording,
and roles. Cite each supporting abstract by PMID and exact quotation.

Resume the same checkpoint by adding `--appraisal-notes`:

```bash
python scripts/claim_workflow.py \
  --worklist /path/to/one-claim-worklist.json \
  --targeted-handoff /path/to/handoff.json \
  --run-dir /path/to/new-workflow-run \
  --appraisal-notes /path/to/appraisal-notes.json
```

Successful appraisal saves `targeted-assessment-draft.json` with status
`targeted_draft_requires_review`. An invalid submission leaves the waiting
checkpoint available for a corrected submission. Rerunning the same accepted
submission reuses the draft. This handoff makes no model calls and issues no
verdict. The draft requires critical review.

## Search for body-fat measurements

The first PubMed query keeps the original claim anchors and planner expansions.
For a body-fat outcome, the exploratory query looks for “fat mass” or “body fat”
regardless of the direction of change. For a comma-separated food list that
includes both animal foods and produce, the query pairs a food from each group.
It also allows dietary patterns proposed by the planner. These patterns are
discovery terms. Check the actual foods and exclusions during screening.

Each plan still allows up to two queries of 50 records each. The controller
can replan once after zero results within its two planner attempts. Start a
fresh run directory when testing changed retrieval code. Previous retrieval
snapshots retain their original queries and results.

## Compare screening shortlists

For body-fat claims, the video runner can reserve one screening slot for an
abstract whose methods or results report body-fat measurement or change. It
keeps the screening budget fixed. The ordinary relevance screen still checks
the exposure, outcome, and context. When screened sources have equal relevance
and outcome fit, the verifier prefers a source with the recorded cue.

To compare the two shortlists on an existing ranking, without retrieval or a
model call, run:

```bash
python scripts/select_screening_sources.py \
  --ranking-summary /path/to/ranking-summary.json \
  --screen-top-k 3
```

When the outcome specifies magnitude, such as “lose a lot of fat”, the
reserved slot first looks for a numerical change attached to fat mass or
body fat in a structured Results or Findings section. If none is found, the
existing measurement rule applies. An amount describing the starting diet
alone does not activate this preference. A numerical cue can break ties
between screened sources with the same relevance, endpoint fit, exposure
fit, context fit and design priority.

The pattern accepts increases and zero changes. It can miss unstructured
abstracts or unfamiliar wording. Review the exact quote for units, comparison
groups, population, intervention and follow-up. A cue cannot establish how
much counts as “a lot” or how soon counts as “quickly”.

### Replay the saved nutrition example

From the repository root with the project environment active, run

```bash
python scripts/select_screening_sources.py --relocated --screen-top-k 3 \
  --ranking-summary data/processed/claim-contract-pilot-v1/claims/*/ranking/ranking-summary.json
```

Use `--relocated` for an intact copy of a saved run. Keep the ranking and
retrieval folders together under the original layout. The loader resolves
paths relative to the copied run and verifies the stored hashes.

On this 45-abstract development example the first two papers stay in place.
The third slot changes from [PMID 33916669](https://pubmed.ncbi.nlm.nih.gov/33916669/)
to [PMID 25178568](https://pubmed.ncbi.nlm.nih.gov/25178568/), originally sixth.
The trial reports a between-group difference in fat-mass change of −1.5%
at 12 months. The −3.5 kg figure concerns body weight. The trial compared
low-carbohydrate and low-fat diets. It leaves the exact food list and rapid
onset unresolved. This replay checks shortlist selection on existing records.
It cannot measure the new search query’s retrieval performance.

### Keep the claimed quantities separate

The verification checklist uses the verbatim context, exposure, and outcome
phrases to identify what an amount describes. A claim containing both
“eating a lot of processed foods” and “lose a lot of fat” gets separate
requirements for the starting diet and the size of the outcome. The
appraisal must assess both requirements and the original timing language
without inventing thresholds. New drafts use the checklist order for
criterion IDs. Use a fresh output directory when applying this change to a
previously saved run.

For a selected body-fat source with a recorded outcome cue, the verifier also
retains a matching quotation from the abstract's results or findings section
in the whole-claim criterion and its citations. The provenance records the
retained passage. This preserves the source's wording alongside the model's
assessment and leaves the claim judgment for review.

## Limitations

Quotation matching proves only that text exists in the supplied abstract, not that it scientifically supports the model's interpretation. The simple risk checks are deliberately conservative and can miss errors or flag correct statements. The second review used the same local model and is not an independent medical expert assessment. The four final verdicts (`supported`, `refuted`, `misleading`, `insufficient_evidence`) remain defined by the existing adjudicator; this package emits **none** of them. The complete benchmark folder stays untouched. Do not commit raw videos, large processed data, transcripts or secrets.
