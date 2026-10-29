"""Expandable architecture view. Display only; no model calls."""
import html
import streamlit as st
import streamlit.components.v1 as components

STAGES = [
    (
        "Video input",
        "Python / run_video.py",
        "Local video or supplied transcript JSON",
        "Saved input and run configuration",
        "A supplied transcript is a separate input path. It does not demonstrate video transcription."
    ),
    (
        "Speech and on-screen text",
        "FFmpeg / Whisper / OpenCV / Tesseract",
        "Audio and frames from a video",
        "Spoken transcript, OCR and timestamps",
        "This stage runs for video inputs. Supplied transcripts skip video processing. OCR may contain recognition errors."
    ),
    (
        "Extract and structure claims",
        "Ollama Qwen3:4B / Pydantic",
        "Transcript and available on-screen text",
        "Provisional claims with exposure, outcome and context",
        "Ground claim wording in the source. Preserve magnitude and timing. Ambiguous requirements need clarification."
    ),
    (
        "Retrieve biomedical literature",
        "PubMed / NCBI E-utilities",
        "Claim concepts and bounded search queries",
        "Candidate PubMed records and available abstracts",
        "Search matches are candidates, not proof. Broader component searches do not establish the whole claim."
    ),
    (
        "Bi-encoder passage ranking",
        "Sentence Transformers / S-PubMedBert-MS-MARCO",
        "Claim and cached abstract passages",
        "Passages ordered by semantic similarity",
        "Encode claim and passage separately. Scores measure relevance, not truth. Model input limits can affect ranking."
    ),
    (
        "Cross-encoder reranking",
        "Transformers / MedCPT-Cross-Encoder",
        "Claim paired with candidate passages",
        "A refined relevance ranking",
        "Score claim-passage pairs jointly. A highly ranked paper can still study the wrong population, intervention or outcome."
    ),
    (
        "Screen source applicability",
        "Structured LLM screening / quotation IDs",
        "Ranked candidates and claim requirements",
        "Exposure, outcome and context match assessments",
        "Separate direct evidence, partial matches and unrelated sources. Weight loss must not be substituted for body-fat loss."
    ),
    (
        "Appraise evidence and draft assessment",
        "Source appraisal / Pydantic / evidence synthesis",
        "Selected source text and claim requirements",
        "Criterion conclusions, quotations and evidence gaps",
        "Assess design, population, comparisons and measured results. Assessments cover the supplied abstracts; they are not exhaustive literature reviews."
    ),
    (
        "Review and adjudicate",
        "Critical review / deterministic adjudication rules",
        "Assessment draft and citation checks",
        "Accepted assessment or a recorded review blocker",
        "Review gates remain active. Failed checks pause processing. Model or assisted review is not independent expert validation."
    ),
    (
        "Verdict and saved report",
        "run_video.py / JSON / Markdown / EvidenceLens",
        "Accepted assessments and recorded workflow state",
        "Claim results, evidence links, scope and run status",
        "A completed assessment may conclude insufficient evidence. A service or software failure is a paused workflow, not a scientific verdict."
    ),
]

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>EvidenceLens architecture</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#f5f5f5;color:#181818;font:14px/1.65 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
header{display:flex;align-items:center;justify-content:space-between;gap:20px;padding:24px;border:1px solid #ccc;background:white}
h1{font-size:25px;letter-spacing:-1px;margin:5px 0}
p{margin:6px 0}
small,.muted{color:#626262}
button{padding:12px 16px;border:1px solid #181818;background:#181818;color:#fff;font:inherit;cursor:pointer}
#map{position:relative;padding:28px 22px}
#edges{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;overflow:visible}
#grid{position:relative;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:44px 28px}
details{border:1px solid #999;background:white;min-width:0}
details[open]{grid-column:1/-1;border-color:#181818}
summary{list-style:none;cursor:pointer;min-height:125px;padding:20px;display:flex;gap:14px;align-items:center}
summary::-webkit-details-marker{display:none}
.number{font-size:12px;border:1px solid #aaa;padding:7px}
.title{font-size:16px;font-weight:700;flex:1}
.plus{font-size:22px}
details[open] .plus{transform:rotate(45deg)}
.body{padding:0 24px 24px}
.tools{padding:10px 0;border-top:1px solid #ddd;color:#555}
.io{display:grid;grid-template-columns:1fr 1fr;gap:20px;margin:15px 0}
.io div{background:#f0f0f0;padding:15px}
.label{font-size:11px;letter-spacing:2px;display:block;margin-bottom:7px}
.scope{border-left:3px solid #555;padding-left:14px}
.separate{margin:14px 22px 24px;padding:22px;border:1px dashed #777;background:white}
.separate h2{font-size:18px;margin:0 0 10px}
@media(max-width:740px){
  #grid{grid-template-columns:1fr}
  header{display:block}
  button{margin-top:14px}
  .io{grid-template-columns:1fr}
}
@media print{
  body{background:white;font-size:10pt}
  header{padding:0 0 14px;border:0}
  button,#edges,.plus{display:none!important}
  #map{padding:16px 0}
  #grid{display:block}
  details{margin:0 0 24px;break-inside:avoid}
  details:not(:last-child)::after{
    content:'\2193';display:block;text-align:center;
    margin-bottom:-25px;transform:translateY(4px)
  }
  summary{min-height:0;padding:12px}
  .body{padding:0 14px 14px}
  .separate{margin:0;break-inside:avoid}
  .io{gap:12px;margin:10px 0}
}
</style>
</head>
<body>
<header>
  <div>
    <small>EVIDENCELENS / SYSTEM ARCHITECTURE</small>
    <h1>From video to reviewed evidence</h1>
    <p class="muted">Click a workflow block to expand its implementation.</p>
  </div>
  <button id="print" type="button">Print / Save PDF</button>
</header>

<div id="map">
  <svg id="edges" aria-hidden="true"></svg>
  <main id="grid">__STAGES__</main>
</div>

<aside class="separate">
  <small>SEPARATE EVALUATION BRANCH</small>
  <h2>HealthFC classification evaluation</h2>
  <p>Dataset claim + supplied evidence sentences
  &rarr; local model prediction
  &rarr; comparison with reference label
  &rarr; accuracy, precision, recall, F1 and prediction coverage.</p>
  <p class="muted">
  Used for classifier evaluation, not training or evidence for video claims.
  These scores do not measure video extraction, PubMed retrieval or
  end-to-end workflow accuracy. View the saved numbers in Evaluation.
  </p>
</aside>

<script>
const nodes = [...document.querySelectorAll('details')];
const map = document.querySelector('#map');
const svg = document.querySelector('#edges');

function draw(){
  const box = map.getBoundingClientRect();
  svg.setAttribute('viewBox', `0 0 ${box.width} ${box.height}`);
  svg.innerHTML = '<defs><marker id="tip" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0 0 L7 3.5 L0 7" fill="#555"/></marker></defs>';

  nodes.slice(0,-1).forEach((node,i)=>{
    const a = node.getBoundingClientRect();
    const b = nodes[i+1].getBoundingClientRect();
    let d;

    if(Math.abs(a.top-b.top)<5){
      const x = a.right-box.left;
      const y = (a.top+a.bottom)/2-box.top;
      d = `M${x},${y} H${b.left-box.left-5}`;
    }else{
      const x = (a.left+a.right)/2-box.left;
      const y = a.bottom-box.top;
      const xx = (b.left+b.right)/2-box.left;
      const yy = b.top-box.top-5;
      const mid = y+(yy-y)/2;
      d = `M${x},${y} V${mid} H${xx} V${yy}`;
    }

    const path = document.createElementNS(
      'http://www.w3.org/2000/svg','path'
    );
    path.setAttribute('d',d);
    path.setAttribute('fill','none');
    path.setAttribute('stroke','#555');
    path.setAttribute('stroke-width','1.5');
    path.setAttribute('marker-end','url(#tip)');
    svg.appendChild(path);
  });
}

new ResizeObserver(()=>requestAnimationFrame(draw))
  .observe(document.querySelector('#grid'));

nodes.forEach(node=>node.addEventListener(
  'toggle',()=>requestAnimationFrame(draw)
));
window.addEventListener('resize',draw);
draw();

let previous = null;

function expandForPrint(){
  if(previous===null) previous = nodes.map(node=>node.open);
  nodes.forEach(node=>node.open=true);
}

window.addEventListener('beforeprint',expandForPrint);
window.addEventListener('afterprint',()=>{
  if(previous){
    nodes.forEach((node,i)=>node.open=previous[i]);
    previous=null;
  }
  draw();
});

document.querySelector('#print').onclick=()=>{
  expandForPrint();
  requestAnimationFrame(()=>requestAnimationFrame(()=>window.print()));
};
</script>
</body>
</html>"""

def document():
    cards = []
    for i, values in enumerate(STAGES, 1):
        title, tools, source, output, scope = map(html.escape, values)
        cards.append(
            f'<details><summary><span class="number">{i:02}</span>'
            f'<span class="title">{title}</span>'
            '<span class="plus" aria-hidden="true">+</span></summary>'
            f'<div class="body"><div class="tools">{tools}</div>'
            '<div class="io"><div><span class="label">INPUT</span>'
            f'{source}</div><div><span class="label">OUTPUT</span>'
            f'{output}</div></div><p class="scope">{scope}</p>'
            '</div></details>'
        )
    return PAGE.replace("__STAGES__", "".join(cards))

def render():
    st.header("Architecture / inside EvidenceLens")
    st.caption(
        "System design, not a completion status for the selected run. "
        "Use Implementation to inspect actual saved outputs."
    )
    components.html(document(), height=1050, scrolling=True)
