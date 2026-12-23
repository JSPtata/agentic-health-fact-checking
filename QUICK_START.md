# Run the reviewed demonstration

From the repository root, use the project virtual environment. The replay
uses the saved assessments and requires zero model generation calls.

```bash
DEMO_DIR="$(mktemp -d "${TMPDIR:-/tmp}/health-reviewed.XXXXXX")" &&
.venv/bin/python scripts/project_claim_status.py --finish-reviewed \
  --include-reviewed data/experiments/fitness-02-c001/20261019T070530Z-785dd27d/data/processed/verification-local-v1/verification-assisted.json \
  --include-reviewed data/processed/claim-workflow-demo-v1/assisted-review-v1/fitness-02-c002.json \
  --include-reviewed data/processed/claim-workflow-demo-v1/assisted-review-v1/fitness-02-c003.json \
  --include-reviewed data/processed/claim-workflow-demo-v1/assisted-review-v1/fitness-02-c006.json \
  --include-reviewed data/diagnostics/nutrition-01-assessment-reviewed-v1/assessment-reviewed.json \
  --finish-dir "$DEMO_DIR"
```

Expect `complete_with_abstentions`, five adjudications, three abstentions,
and zero model calls. Read `"$DEMO_DIR/final-report.md"` for the claim
dispositions and source quotations. Each replay writes a new checkpoint
and report.

## Replay a screening shortlist

The saved nutrition pilot includes the PubMed evidence and ranking files.
The following command holds them fixed and compares the two three-paper
shortlists without calling PubMed or Ollama.

```bash
.venv/bin/python scripts/audit_body_fat_evidence.py \
  data/processed/claim-contract-pilot-v1/claims/79443ea88e6b7475/retrieval/evidence-input.json \
  --ranking-summary data/processed/claim-contract-pilot-v1/claims/79443ea88e6b7475/ranking/ranking-summary.json \
  --relocated
```

For a local run, pass its `retrieval/evidence-input.json` and
`ranking/ranking-summary.json`. Use `--relocated` when the complete claim
directory was moved from its original location. Supply the evidence JSON
alone to audit the saved abstracts without replaying the shortlist.

For the results and a presentation order, see [Submission guide](docs/submission.md).

## Explore an ambiguous outcome in the video runner

For recognized phrases such as “dryness within our own bodies,” the video
runner can search PubMed for skin dryness or hydration and for whole-body
hydration. It requests up to five records per interpretation and preserves the
original claim wording. As with regular PubMed runs, set the contact email
through the NCBI_EMAIL environment variable.

The report lists the interpretations and candidate PMIDs and pauses for outcome
clarification. The searches and abstracts are saved in
exploratory-retrieval.json. This path ends before screening, verification, or
adjudication. Other vague phrases without configured interpretations still
require clarification.
