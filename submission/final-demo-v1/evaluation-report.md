# Health-claim fact-checking: evaluation pilot

**Scope:** Qwen3:4B evidence-provided classification baseline, not end-to-end video pipeline accuracy.

HealthFC development sample: 30 claims, 10 per class, random seed 42. The model received the claim and supplied evidence sentences. Reference labels, explanations and verdict fields were excluded from model prompts.

| Metric | Result |
|---|---:|
| Accuracy | 70.00% |
| Macro precision | 69.44% |
| Macro recall | 70.00% |
| Macro-F1 | 68.18% |
| Coverage | 100.00% |

| Class | Precision | Recall | F1 | Examples |
|---|---:|---:|---:|---:|
| supported | 75.00% | 90.00% | 81.82% | 10 |
| not_enough_information | 66.67% | 80.00% | 72.73% | 10 |
| refuted | 66.67% | 40.00% | 50.00% | 10 |

## Confusion matrix

Rows are reference labels; columns are predictions.

| Reference / prediction | Supported | Insufficient | Refuted | Missing |
|---|---:|---:|---:|---:|
| supported | 9 | 1 | 0 | 0 |
| not_enough_information | 0 | 8 | 2 | 0 |
| refuted | 3 | 3 | 4 | 0 |

## Interpretation and limitations

Recognizing refuted claims was the weakest area in this sample. This is a small development pilot, not an official benchmark split or independent clinical validation. The supplied evidence was selected by fact-checkers and may contain verdict cues. Model training-data overlap was not assessed. These scores do not measure video transcription, extraction, PubMed retrieval or the complete verification and adjudication pipeline.

The saved workflow demonstration retains its assisted-review disclosures and evidence limits.

## Attribution

Vladika, Schneider and Matthes (2024), *HealthFC: Verifying Health Claims with Evidence-Based Medical Fact-Checking*, LREC-COLING, pp. 8095–8107.

https://aclanthology.org/2024.lrec-main.709/

Dataset: Medizin-transparent article authors and University for Continuing Education Krems. CC BY-NC-ND 4.0.

https://github.com/jvladika/HealthFC

<!-- PROMPT-COMPARISON-START -->
## Controlled prompt comparison

Both prompts used the same 30 fresh claims, supplied evidence, reference labels and local model digest. There were 10 claims per class, with no overlap with the initial development sample.

| Prompt | Correct | Accuracy | Macro-F1 | Coverage |
|---|---:|---:|---:|---:|
| Original | 19/30 | 63.33% | 63.65% | 100.00% |
| Revised | 18/30 | 60.00% | 56.15% | 100.00% |

**Decision: retain the original prompt.** The revision did not improve observed performance on this sample. Statistical significance has not been established.

The initial 70.00% accuracy / 68.18% macro-F1 pilot used different claims and remains a separate development result. These experiments measure evidence-provided classification, not end-to-end video verification.
<!-- PROMPT-COMPARISON-END -->
