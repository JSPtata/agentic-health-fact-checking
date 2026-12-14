# Health claim fact-checking submission

The project checks individual health claims from short videos. It records what
the speaker claimed, which evidence was retrieved, how it was screened, and
whether the available evidence and review support adjudicating that claim.
The runnable reviewed demonstration starts from saved assessments. The
separate nutrition run exercises extraction, PubMed search, ranking, screening
and drafting on a supplied transcript.

## Demonstration

1. Run the [reviewed replay](../QUICK_START.md). It completes eight
   dispositions with five reviewed insufficient-evidence verdicts and
   three scope abstentions. The replay makes zero model calls.
2. Show why the stretch-on-waking claim needs a timing check. Evidence
   about stretching and circulation generally leaves the waking-specific
   recommendation unresolved. The saved follow-up screened three more
   abstracts and found no direct matches for that timing criterion.
3. Run the [nutrition shortlist replay](../QUICK_START.md#replay-a-screening-shortlist).
   With the same 45 abstracts and three screening slots, semantic ranking
   surfaced zero papers with a recognized numerical body-fat result.
   Outcome-aware selection surfaced one by promoting PMID 25178568 from sixth
   place. That trial reported a between-group fat-mass difference at 12 months
   for low-carbohydrate and low-fat diets. The video's exact diet and claim of
   rapid change still require separate evidence. [PMID 25178568](https://pubmed.ncbi.nlm.nih.gov/25178568/)
4. Explain why the fresh nutrition run paused. It produced an assessment
   draft for review. The two appraised sources concerned weight-loss
   maintenance and Paleolithic diet adherence. The assessment gave
   insufficient evidence for the exact diet switch, starting population,
   magnitude and speed. The draft carries no adjudicated verdict.

## Evidence from the live nutrition run

Both saved searches used the same extracted claim wording. The focused query
returned zero results in each run. The exploratory queries reported 183
matches in the earlier run and 140 in the newer run. Each requested 50 PMIDs.
The count below covers usable abstracts. Both saved sets were audited using
the same updated detector.

| Development run | Usable abstracts | Body-fat cues | Numerical cues |
|---|---:|---:|---:|
| Earlier search | 49 | 1 | 0 |
| Outcome-focused search | 48 | 15 | 2 |

The gymnasts' trial reported mean fat mass of 5.3 kg before and 3.4 kg after
30 days on a modified ketogenic diet. A separate six-month pilot in adults
with osteogenesis imperfecta reported body-fat percentages of 32.9 and 29.9.
The original detector missed these two formats on the same set of 48
abstracts. The updated detector recognizes them. Both studies differ from
the video's population or intervention. Other reporting formats can still
escape the detector. [PMID 22835211](https://pubmed.ncbi.nlm.nih.gov/22835211/) and [PMID 38429777](https://pubmed.ncbi.nlm.nih.gov/38429777/)

Saved input SHA-256 values

- Earlier search `c937dde545659b2ac892d1a36458505110187265a975c5ff88fa03fb28ba9945`
- Outcome-focused search `9f3c62a8502eb90a6d8f6c36d222b2dd73070009f58f704daa027fbd657eaecc`

### Shortlist replay on the live nutrition run

The Mac replay used the same 48 abstracts and cross-encoder ranking for both
shortlists. With three available slots, the semantic baseline contained zero
papers with a recognized numerical body-fat result. Outcome-aware selection
kept the first two papers and brought PMID 22835211 from rank 13 into slot 3,
raising that count to one. The promoted paper was a candidate for screening.
The earlier verification draft appraised a different set of papers.

Mac audit SHA-256 `6a039d64a73935bca00344f76001685e3100212a6441debc468bc94b5e4e1836`.

## Evaluation scope

| Result | What it measures |
|---|---|
| 5 adjudications and 3 abstentions | Disposition coverage on the assisted reviewed demo |
| 0 to 1 numerical cue in three slots | Shortlist behavior on one saved, fixed development pool |
| 1 to 15 body-fat cues across the two searches | Lexical coverage in two live candidate pools for one claim |
| 21/30 correct and 68.18% macro-F1 | Evidence-provided classification on the original HealthFC development sample |
| 19/30 original vs 18/30 revised | A separate paired HealthFC prompt comparison, which favored retaining the original prompt in that sample |

The live PubMed queries were run separately and the result sets can depend on
PubMed's index and ranking at execution time. The decoded counts measure
what the heuristic surfaced. Judging relevance and measuring recall require
independent source labels. Measuring autonomous video accuracy requires
independently assessed held-out videos. [HealthFC evaluation details](../submission/final-demo-v1/evaluation-report.md)

## Software checks

Run the scientific-workflow suite with
`.venv/bin/python -m unittest discover -s scientific_revision_v5/tests`.
The repository-wide Pytest run currently stops during collection of four
legacy modules. The failures concern the older model definitions, video
collection helpers, and Whisper preprocessing import. The submission uses
the documented reviewed replay and saved-transcript workflow.
