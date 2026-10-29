STAGES = [{'title': 'Video input', 'tag': '01 · Collect', 'summary': 'Start with a saved video or an explicitly supplied transcript.', 'tools': ['Python', 'yt-dlp · collection utility', 'run_video.py'], 'input': 'A local video file, or transcript/OCR JSON.', 'process': 'The collection utility can download configured public video sources. The connected runner accepts a local video or supplied transcript. A supplied transcript has user-declared video provenance; it is not proof that transcription was checked.', 'output': 'A saved input and a run directory with input/configuration bindings.', 'scripts': 'collect_videos.py · run_video.py', 'limit': 'Downloading a clip is collection, not evidence that its claims are true. Raw videos are not required for replaying a saved report.', 'say': 'We begin with a video or an existing transcript. The system records the input so later results can be traced back to their source.'}, {'title': 'Speech & on-screen text', 'tag': '02 · Prepare', 'summary': 'Turn audio and sampled video frames into text.', 'tools': ['FFmpeg', 'Whisper', 'OpenCV', 'Tesseract / pytesseract'], 'input': 'Video audio and sampled frames.', 'process': 'FFmpeg extracts audio. Whisper performs speech recognition. OpenCV supports frame sampling, and Tesseract reads visible text from frames. Saved transcripts can be reused instead of repeating processing.', 'output': 'Transcript text/segments and available OCR text with timestamps.', 'scripts': 'process_videos.py · run_video.py', 'limit': 'Speech recognition and OCR can make mistakes. Noisy on-screen text should not become a health claim without checking its source.', 'say': 'Whisper reads the speech, and OCR captures visible text. These are input-processing tools; they do not check whether a health statement is correct.'}, {'title': 'Extract health claims', 'tag': '03 · Structure', 'summary': 'Identify checkable assertions and preserve the speaker’s qualifiers.', 'tools': ['Qwen3:4B through Ollama', 'Structured JSON', 'Source-grounding checks'], 'input': 'Transcript and OCR text.', 'process': 'A language model proposes claim text, exposure, outcome and context. Validators check the output format and grounding in the source. The claim should preserve timing, magnitude, population and restrictions rather than turn a fragment into a new assertion.', 'output': 'Provisional claim records with stable claim IDs.', 'scripts': 'extract_claims.py · run_video.py', 'limit': 'A valid JSON claim can still be scientifically or semantically wrong. Source-grounded extraction is provisional, not a verified health verdict.', 'say': 'For each claim we identify what is being recommended, what effect is promised and under what conditions. We retain words such as always or quickly because they change the claim.'}, {'title': 'Retrieve biomedical research', 'tag': '04 · Search', 'summary': 'Build bounded concept queries and retrieve PubMed records.', 'tools': ['PubMed', 'NCBI E-utilities', 'esearch / efetch', 'JSON/XML caching'], 'input': 'The structured claim and its search concepts.', 'process': 'The retrieval controller compiles PubMed queries, searches for PMIDs and fetches available abstracts. Focused searches and broader discovery can find related evidence, but broad component matches do not establish the exact claim. Search queries, counts and source snapshots are retained.', 'output': 'A candidate pool of PubMed records, abstracts and search metadata.', 'scripts': 'retrieval_controller.py · verification_tools.py', 'limit': 'The system does not always retrieve exactly 100 documents. Search budgets vary, some records lack abstracts, and the connected runner is not an exhaustive full-text search.', 'say': 'PubMed is a biomedical literature database. It supplies candidate research, but a paper appearing in PubMed does not mean it supports the video’s claim.'}, {'title': 'Bi-encoder ranking', 'tag': '05 · Rank', 'summary': 'Find passages whose meaning is related to the claim.', 'tools': ['Sentence Transformers', 'pritamdeka/S-PubMedBert-MS-MARCO'], 'input': 'The claim and cached candidate abstracts/passages.', 'process': 'The bi-encoder represents the query and passages separately as vectors. Similarity helps prioritize semantically related material. Passage windows help manage input limits; full saved abstracts remain available for appraisal.', 'output': 'A provisional relevance ordering with passage and article identifiers.', 'scripts': 'rank_cached_passages.py', 'limit': 'Similarity is not a truth probability. Relevant text may support, oppose or merely mention a claim. Model input limits can affect ranking.', 'say': 'This is the fast relevance stage. It brings related research toward the top, but it has not decided whether the claim is true.'}, {'title': 'Cross-encoder reranking', 'tag': '06 · Refine', 'summary': 'Re-examine claim–passage pairs for relevance.', 'tools': ['ncbi/MedCPT-Cross-Encoder', 'Hugging Face Transformers'], 'input': 'Candidate claim–passage pairs from the ranking stage.', 'process': 'The cross-encoder processes the query and passage jointly. This can capture interactions missed by separate embeddings and provides a second relevance ordering. Scores and selected passage references are saved.', 'output': 'Reranked candidates for subsequent screening.', 'scripts': 'rerank_cross_encoder.py', 'limit': 'Reranking does not itself verify scientific applicability. A general nutrition paper can still rank highly for a specific diet claim.', 'say': 'The second ranker reads the claim and passage together. We use it to refine relevance, not to assign a medical verdict.'}, {'title': 'Screen applicability', 'tag': '07 · Match', 'summary': 'Check the exposure, outcome and context against the actual study.', 'tools': ['Qwen3:4B / Ollama', 'Structured source cards', 'Quotation IDs'], 'input': 'Ranked abstracts and the exact claim.', 'process': 'Screening checks whether a source concerns the exposure, measured outcome and context of the claim. Source-role and endpoint diagnostics help distinguish direct evidence, partial matches and unrelated material. Cited quotation IDs are checked against saved source text.', 'output': 'Provisional screening decisions, source cards and explicit scope gaps.', 'scripts': 'screen_relevance_batch.py · assess_source_roles.py · check_endpoint_alignment.py', 'limit': 'A real quotation does not guarantee a correct interpretation. Weight loss, fat mass and body-fat percentage must not be substituted for one another.', 'say': 'Here we ask whether the paper actually studies our question. A study of weight loss over months cannot automatically prove a claim of very rapid body-fat loss.'}, {'title': 'Appraise & synthesize', 'tag': '08 · Interpret', 'summary': 'Preserve study findings, then assess all material claim requirements.', 'tools': ['Pydantic validation', 'Exact source quotations', 'Bounded model requests'], 'input': 'Selected abstracts, screening records and a claim requirement checklist.', 'process': 'Appraisal records design, population, intervention/comparator, outcomes, results and limitations. Claim-level synthesis assesses the whole claim plus context, magnitude and timing. A separate per-source appraisal pilot was added to make complete abstracts fit local requests.', 'output': 'An unapproved assessment draft with criteria, citations and evidence gaps.', 'scripts': 'prepare_assessment_draft.py · appraise_sources_local.py · synthesize_source_cards.py', 'limit': 'The per-source pilot is separate development work, not a guarantee that every new-video run completes. Small-context models can misread design, negation and comparisons.', 'say': 'We separate what the study reports from what it can justify about the claim. The output is still a draft, and missing evidence is not automatically proof that a claim is false.'}, {'title': 'Review & adjudicate', 'tag': '09 · Decide', 'summary': 'Check the assessment before applying verdict rules.', 'tools': ['LangGraph', 'Pydantic schemas', 'Deterministic adjudication rules'], 'input': 'An assessment draft and a review record.', 'process': 'Review checks source interpretation, claim coverage, citations and unresolved objections. LangGraph coordinates workflow state and routing. Adjudication applies the project’s rules to reviewed criteria; blocked or unclear cases should not receive an invented verdict.', 'output': 'A recorded disposition or a blocked/clarification state, with review provenance.', 'scripts': 'claim_workflow.py · apply_assessment_review.py · adjudicate_batch.py · adjudicate_claim.py', 'limit': 'LangGraph organizes execution; it does not supply scientific correctness. Assisted or model review is not independent clinical validation.', 'say': 'The workflow controller decides what happens next. The review gate prevents an unfinished assessment from silently becoming a final verdict.'}, {'title': 'Report & evaluate', 'tag': '10 · Communicate', 'summary': 'Show traceable results and measure a clearly defined component.', 'tools': ['Markdown / JSON / HTML', 'SHA-256 artifact hashes', 'HealthFC', 'Python metric calculations'], 'input': 'Saved workflow dispositions and separate benchmark predictions.', 'process': 'Reports retain claim wording, citations, evidence limits and review method. JSON checkpoints and hashes support inspection and resumption. The HealthFC pilot separately evaluates Qwen3:4B using supplied evidence sentences, with precision, recall, F1, accuracy, coverage and confusion matrices.', 'output': 'Saved reports, an offline demo and reproducible classification experiment records.', 'scripts': 'run_video.py · project_claim_status.py · evaluate_healthfc.py · evaluate_healthfc_v2.py', 'limit': 'Classifier benchmark scores are not video-to-verdict accuracy. HealthFC evidence is fact-checker-selected and may contain verdict cues; training-data overlap was not assessed.', 'say': 'Our final report is traceable to evidence. Separately, we measured a small classification baseline; we do not claim that its score measures the entire video pipeline.'}]
TOOLS = [['Python', 'Processing, CLI runners, validation glue, metric calculations and artifact generation.', 'Project implementation'], ['FFmpeg + Whisper', 'Audio extraction and speech recognition.', 'Input preparation'], ['OpenCV + Tesseract', 'Frame sampling and on-screen text recognition through pytesseract.', 'Input preparation'], ['yt-dlp', 'Video collection utility; the runner accepts local videos or transcripts.', 'Collection'], ['PubMed + NCBI E-utilities', 'Biomedical literature search and retrieval of records and abstracts.', 'Evidence discovery'], ['S-PubMedBert-MS-MARCO', 'Bi-encoder embedding model accessed through Sentence Transformers.', 'Relevance ranking'], ['MedCPT-Cross-Encoder', 'Joint query–passage scoring through Hugging Face Transformers.', 'Relevance reranking'], ['Ollama + Qwen3:4B', 'Local model serving for the reported classifier experiments and local workflow development.', 'Local inference'], ['Gemini / OpenRouter', 'Alternative providers explored during development; service availability and API compatibility varied.', 'Provider experiments; not required for this offline demo'], ['Pydantic', 'Structured schemas and checks for assessments, citations and review records.', 'Validation'], ['LangGraph', 'Claim-state routing and persistent workflow control alongside project checkpoints.', 'Orchestration'], ['JSON + SHA-256', 'Saved inputs, raw responses, source snapshots, code/configuration bindings and artifact hashes.', 'Auditability'], ['HealthFC', '750-row dataset available locally; two disjoint, balanced 30-claim samples used in development experiments.', 'Component evaluation'], ['Git + GitHub', 'Version control and sharing project code and selected artifacts with teammates.', 'Collaboration'], ['HTML + CSS + JavaScript', 'Offline presentation of existing results and this interactive walkthrough.', 'Demo interface']]

import hashlib
import html
import json
import shutil
import zipfile
from datetime import datetime
from pathlib import Path

root = Path("submission/final-demo-v1")
esc = lambda value: html.escape(str(value))
metrics = json.loads((root / "evaluation/metrics.json").read_text())

css = """
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;background:#0b1423;color:#eaf2ff;font:16px/1.7 system-ui}
main{max-width:1100px;margin:auto;padding:30px}
a{color:#83e4c2}h1{font-size:clamp(32px,5vw,58px);line-height:1.1;letter-spacing:-2px}
h2{margin-top:35px}nav{display:flex;gap:10px;flex-wrap:wrap;margin:25px 0}
button,nav a{font:inherit;padding:10px 15px;border:1px solid #35516b;background:#173047;color:#eaf2ff;border-radius:9px;text-decoration:none;cursor:pointer}
details,.panel{background:#122238;border:1px solid #2a425c;border-radius:13px;margin:14px 0}
summary{cursor:pointer;padding:21px;font-size:20px;font-weight:700}
.body,.panel{padding:23px}.muted{color:#b0c1d3}
.tag{font-size:11px;text-transform:uppercase;letter-spacing:2px;color:#83e4c2}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0}
.chip{font-size:12px;padding:4px 10px;border:1px solid #35546d;border-radius:20px;color:#bcdcff;overflow-wrap:anywhere;max-width:100%}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:15px;margin:20px 0}
.box{background:#172b42;padding:18px;border-radius:10px}
.limit{border-left:3px solid #dbb074;padding:15px;background:#2a2730;color:#e9d8bd;margin:20px 0}
.speaker{background:#10342e;border:1px solid #326654;border-radius:10px;padding:20px;margin:20px 0}
.scroll{overflow:auto}table{width:100%;border-collapse:collapse;font-size:14px}
th,td{padding:13px;text-align:left;border-bottom:1px solid #30465f}
.presenting .speaker{font-size:24px}.presenting .process{font-size:19px}
button,a,summary{outline-offset:5px}
footer{margin-top:35px;font-size:12px;color:#b0c1d3}
@media(max-width:650px){main{padding:18px}.grid{grid-template-columns:1fr}}
@media print{body{background:white;color:black}nav,button{display:none}
details,.panel,.box,.speaker,.limit{background:white;color:black}.muted{color:#444}}
"""

page = (
    '<!doctype html><html lang="en"><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width,initial-scale=1">'
    '<title>Inside the workflow · EvidenceLens</title><style>'
    + css + '</style><main>'
    '<div class="tag">EvidenceLens / Project walkthrough</div>'
    '<h1>What happens<br>behind the verdict?</h1>'
    '<p class="muted">Select a stage to explore its tools, inputs, outputs '
    'and presenter notes. This explains the architecture; it is not live processing.</p>'
    '<nav><a href="demo.html">← Results demo</a>'
    '<a href="#architecture">Workflow</a><a href="#toolbox">Toolbox</a>'
    '<a href="#evaluation">Evaluation</a>'
    '<button onclick="document.querySelectorAll(\'details\').forEach(d=>d.open=true)">Expand all</button>'
    '<button onclick="document.body.classList.toggle(\'presenting\')">Presenter text size</button>'
    '<button onclick="window.print()">Print / PDF</button></nav>'
    '<h2 id="architecture">Explore the workflow</h2>'
)
notes = "# Workflow presenter notes\n\nSaved-results demonstration, not a live execution trace.\n\n"

for i, s in enumerate(STAGES, 1):
    page += (
        '<details' + (' open' if i == 1 else '') + '><summary>'
        '<span class="tag">' + str(i).zfill(2) + '</span> '
        + esc(s["title"]) + '</summary><div class="body">'
        '<p class="muted">' + esc(s["summary"]) + '</p>'
        '<div class="chips">'
        + ''.join('<span class="chip">' + esc(t) + '</span>' for t in s["tools"])
        + '</div><div class="grid"><div class="box">'
        '<div class="tag">Input</div>' + esc(s["input"])
        + '</div><div class="box"><div class="tag">Output</div>'
        + esc(s["output"]) + '</div></div>'
        '<h3>What happens</h3><p class="process">' + esc(s["process"])
        + '</p><div class="limit">' + esc(s["limit"])
        + '</div><p class="muted">Relevant scripts: ' + esc(s["scripts"])
        + '</p><div class="speaker"><div class="tag">'
        'What to say to your professor</div>'
        + esc(s["say"]) + '</div></div></details>'
    )
    notes += (
        f"## {i}. {s['title']}\n\n{s['say']}\n\n"
        + "Tools: " + ", ".join(s["tools"])
        + "\n\nLimit: " + s["limit"] + "\n\n"
    )

page += (
    '<div class="limit">Relevance is not a verdict. Ranking finds related '
    'research; verification still needs to assess what the evidence '
    'establishes about the exact claim.</div>'
    '<h2 id="toolbox">The technology stack</h2><div class="grid">'
)
for name, description, role in TOOLS:
    page += (
        '<div class="panel"><div class="tag">' + esc(role)
        + '</div><h3>' + esc(name) + '</h3><p class="muted">'
        + esc(description) + '</p></div>'
    )

page += (
    '</div><h2 id="evaluation">What we measured</h2>'
    '<div class="panel"><p>HealthFC claim + supplied evidence sentences '
    '→ Qwen3:4B → predicted label → reference-label comparison.</p>'
    '<div class="scroll"><table><thead><tr><th>Prompt</th><th>Sample</th>'
    '<th>Accuracy</th><th>Macro-F1</th></tr></thead><tbody>'
)
runs = [("Original", "Initial development sample", metrics)]
for name, label in [("original", "Original"), ("revised", "Revised")]:
    p = root / "evaluation-comparison" / name / "metrics.json"
    if p.exists():
        runs.append((label, "Same fresh sample", json.loads(p.read_text())))

for name, sample, result in runs:
    page += (
        f"<tr><td>{name}</td><td>{sample}</td>"
        f"<td>{result['accuracy_all_selected']*100:.2f}%</td>"
        f"<td>{result['macro_f1_all_selected']*100:.2f}%</td></tr>"
    )

page += (
    '</tbody></table></div><p class="muted">'
    'Only the two fresh-sample runs form a same-sample comparison. '
    'The revision did not outperform the original in that experiment. '
    'No statistical significance is claimed.</p>'
    '<div class="limit">These scores measure evidence-provided '
    'classification, not transcription, extraction, retrieval or full-pipeline '
    'accuracy. Samples are small development experiments. Fact-checker-selected '
    'evidence may contain verdict cues; model training overlap is unknown.</div>'
    '</div><h2>Your presentation sequence</h2><div class="panel"><ol>'
    '<li>Explain the health misinformation problem.</li>'
    '<li>Walk through the stages and tools.</li>'
    '<li>Explain relevance versus support.</li>'
    '<li>Show one saved claim with citations and review limits.</li>'
    '<li>Present the classifier pilot and controlled comparison separately.</li>'
    '<li>Finish with limitations and future evaluation.</li></ol>'
    '<a href="workflow-presenter-notes.md" download>'
    'Download stage-by-stage speaking notes</a></div>'
    '<footer>HealthFC: Vladika, Schneider &amp; Matthes (2024), LREC-COLING. '
    'Dataset: Medizin-transparent authors and University for Continuing '
    'Education Krems · CC BY-NC-ND 4.0.<br>'
    'Saved artifacts and assisted workflow results; not independent clinical '
    'validation. AWS deployment is not part of this demonstration.</footer>'
    '</main><script>let states=[];'
    'addEventListener("beforeprint",()=>{'
    'states=[...document.querySelectorAll("details")].map(d=>[d,d.open]);'
    'states.forEach(([d])=>d.open=true)});'
    'addEventListener("afterprint",()=>states.forEach(([d,o])=>d.open=o));'
    '</script></html>'
)

(root / "workflow.html").write_text(page, encoding="utf-8")
(root / "workflow-presenter-notes.md").write_text(notes, encoding="utf-8")

demo = root / "demo.html"
text = demo.read_text()
if 'href="workflow.html"' not in text:
    link = (
        '<a href="workflow.html" style="display:inline-block;padding:12px;'
        'background:#146b57;color:white;border-radius:8px;margin:12px">'
        'Explore how the project works →</a>'
    )
    if '<div class="topbar">' in text:
        text = text.replace('<div class="topbar">', '<div class="topbar">' + link, 1)
    elif "</main>" in text:
        text = text.replace("</main>", link + "</main>", 1)
    else:
        raise ValueError("Workflow page saved; main demo structure not recognized")
    backups = Path("submission/demo-backups")
    backups.mkdir(parents=True, exist_ok=True)
    shutil.copy2(
        demo,
        backups / ("before-workflow-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".html"),
    )
    demo.write_text(text, encoding="utf-8")

manifest_path = root / "manifest.json"
manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
manifest["files"] = {
    str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
    for p in root.rglob("*") if p.is_file() and p != manifest_path
}
manifest_path.write_text(json.dumps(manifest, indent=2))

archive = root.parent / "health-fact-checking-submission.zip"
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
    for p in root.rglob("*"):
        if p.is_file():
            z.write(p, str(Path(root.name) / p.relative_to(root)))

print("WORKFLOW PAGE READY:", root / "workflow.html")
print("ZIP REFRESHED:", archive)
print("MODEL CALLS: 0; original reports and scores preserved.")
