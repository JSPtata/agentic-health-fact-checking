# Workflow presenter notes

Saved-results demonstration, not a live execution trace.

## 1. Video input

We begin with a video or an existing transcript. The system records the input so later results can be traced back to their source.

Tools: Python, yt-dlp · collection utility, run_video.py

Limit: Downloading a clip is collection, not evidence that its claims are true. Raw videos are not required for replaying a saved report.

## 2. Speech & on-screen text

Whisper reads the speech, and OCR captures visible text. These are input-processing tools; they do not check whether a health statement is correct.

Tools: FFmpeg, Whisper, OpenCV, Tesseract / pytesseract

Limit: Speech recognition and OCR can make mistakes. Noisy on-screen text should not become a health claim without checking its source.

## 3. Extract health claims

For each claim we identify what is being recommended, what effect is promised and under what conditions. We retain words such as always or quickly because they change the claim.

Tools: Qwen3:4B through Ollama, Structured JSON, Source-grounding checks

Limit: A valid JSON claim can still be scientifically or semantically wrong. Source-grounded extraction is provisional, not a verified health verdict.

## 4. Retrieve biomedical research

PubMed is a biomedical literature database. It supplies candidate research, but a paper appearing in PubMed does not mean it supports the video’s claim.

Tools: PubMed, NCBI E-utilities, esearch / efetch, JSON/XML caching

Limit: The system does not always retrieve exactly 100 documents. Search budgets vary, some records lack abstracts, and the connected runner is not an exhaustive full-text search.

## 5. Bi-encoder ranking

This is the fast relevance stage. It brings related research toward the top, but it has not decided whether the claim is true.

Tools: Sentence Transformers, pritamdeka/S-PubMedBert-MS-MARCO

Limit: Similarity is not a truth probability. Relevant text may support, oppose or merely mention a claim. Model input limits can affect ranking.

## 6. Cross-encoder reranking

The second ranker reads the claim and passage together. We use it to refine relevance, not to assign a medical verdict.

Tools: ncbi/MedCPT-Cross-Encoder, Hugging Face Transformers

Limit: Reranking does not itself verify scientific applicability. A general nutrition paper can still rank highly for a specific diet claim.

## 7. Screen applicability

Here we ask whether the paper actually studies our question. A study of weight loss over months cannot automatically prove a claim of very rapid body-fat loss.

Tools: Qwen3:4B / Ollama, Structured source cards, Quotation IDs

Limit: A real quotation does not guarantee a correct interpretation. Weight loss, fat mass and body-fat percentage must not be substituted for one another.

## 8. Appraise & synthesize

We separate what the study reports from what it can justify about the claim. The output is still a draft, and missing evidence is not automatically proof that a claim is false.

Tools: Pydantic validation, Exact source quotations, Bounded model requests

Limit: The per-source pilot is separate development work, not a guarantee that every new-video run completes. Small-context models can misread design, negation and comparisons.

## 9. Review & adjudicate

The workflow controller decides what happens next. The review gate prevents an unfinished assessment from silently becoming a final verdict.

Tools: LangGraph, Pydantic schemas, Deterministic adjudication rules

Limit: LangGraph organizes execution; it does not supply scientific correctness. Assisted or model review is not independent clinical validation.

## 10. Report & evaluate

Our final report is traceable to evidence. Separately, we measured a small classification baseline; we do not claim that its score measures the entire video pipeline.

Tools: Markdown / JSON / HTML, SHA-256 artifact hashes, HealthFC, Python metric calculations

Limit: Classifier benchmark scores are not video-to-verdict accuracy. HealthFC evidence is fact-checker-selected and may contain verdict cues; training-data overlap was not assessed.

