"""Local interface for the existing runner; no verdicts are invented here."""
import hashlib
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
import streamlit as st

APP_NAME = "ClipEvidence"
st.set_page_config(page_title=APP_NAME, layout="wide")
ROOT = Path.cwd()
DATA = ROOT / "data"
META = DATA / "ui-runtime"
META.mkdir(parents=True, exist_ok=True)

if not (ROOT / "scripts/run_video.py").is_file():
    st.error("Start Streamlit from your project folder.")
    st.stop()


def read(path, default=None):
    try:
        return (
            json.loads(path.read_text())
            if path.stat().st_size < 3000000 else default
        )
    except (OSError, ValueError):
        return default


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2))
    temp.replace(path)


def jobfile(folder):
    key = hashlib.sha256(str(folder.resolve()).encode()).hexdigest()[:20]
    return META / "web-jobs" / (key + ".json")


def discover():
    paths = []
    for base in (DATA / "processed", DATA / "experiments"):
        if base.exists():
            paths.extend(p.parent for p in base.rglob("final-report.json"))
    jobs = META / "web-jobs"
    if jobs.exists():
        for path in jobs.glob("*.json"):
            job = read(path, {})
            if job.get("run"):
                paths.append(Path(job["run"]))
    local_runs = {path.resolve() for path in paths}
    return sorted(
        (path for path in local_runs if path.is_relative_to(ROOT) and path.is_dir()),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )


def launch(source, kind, folder, budget, email, job=None):
    process = st.session_state.get("process")
    if process and process.poll() is None:
        raise ValueError("A workflow is already running in this session.")
    if "@" not in email or "\n" in email or "\r" in email:
        raise ValueError("Enter your NCBI contact email.")
    if not source.is_file():
        raise ValueError("Input file is unavailable.")

    runner = ROOT / "scripts/run_video.py"
    check = subprocess.run(
        [sys.executable, str(runner), "--help"],
        capture_output=True, text=True, timeout=15,
    )
    if check.returncode:
        raise ValueError("Runner failed to load: " + check.stderr[-1500:])

    folder.mkdir(parents=True, exist_ok=True)
    job = job or {
        "source": str(source.resolve()),
        "kind": kind,
        "run": str(folder.resolve()),
        "model": "qwen3:4b",
    }
    args = [
        sys.executable, "-u", str(runner),
        "--" + kind, str(source),
        "--run-dir", str(folder),
        "--model", job["model"],
        "--asr-model", "base",
        "--screen-top-k", "3",
        "--verify-sources", "2",
        "--max-new-calls", str(budget),
        "--max-seconds", "300",
    ]
    if "--backend" in check.stdout:
        args += ["--backend", "ollama"]

    # Keep UI files outside the runner's initially empty output directory.
    log = META / "logs" / (folder.name + ".log")
    log.parent.mkdir(exist_ok=True)
    with log.open("ab") as output:
        output.write(b"\n--- Explicit website Run/Resume ---\n")
        output.flush()
        process = subprocess.Popen(
            args,
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            env=dict(
                os.environ,
                HEALTH_MODEL_BACKEND="ollama",
                NCBI_EMAIL=email,
                PYTHONUNBUFFERED="1",
            ),
        )
    job.update(status="running", log=str(log), pid=process.pid)
    write(jobfile(folder), job)
    st.session_state.process = process
    st.session_state.process_folder = str(folder)
    st.session_state.active_root = str(folder)


st.html(f"<style>{Path(__file__).with_name('clipevidence_home.css').read_text()}</style>")
with st.sidebar:
    view = st.radio(
        "View", ["Workspace", "Results", "Evaluation", "Architecture"],
        key="clip_website_view",
    )
    st.divider()
    st.header("Saved runs")
    runs = discover()

    def choose_run():
        if selected_run := st.session_state.run_choice:
            st.session_state.active_root = str(selected_run)

    st.selectbox(
        "Open a saved run", runs, index=None, key="run_choice",
        on_change=choose_run, format_func=lambda path: str(path.relative_to(ROOT)),
    )
    if st.button("Refresh saved runs"):
        st.rerun()

# EVIDENCELENS_ARCHITECTURE_VIEW_V1
if view == 'Architecture':
    from evidencelens_architecture import render
    render()
    st.stop()

# EVIDENCELENS_RESULTS_VIEW_V1
if view == 'Results':
    from evidencelens_results import render
    render(ROOT)
    st.stop()

if view == "Evaluation":
    st.header("HealthFC / evidence-provided classification")
    rows = []
    for name, label in [
        ("healthfc-local-pilot-v1", "Original / initial sample"),
        ("healthfc-baseline-fresh-v1", "Original / fresh sample"),
        ("healthfc-local-pilot-v2", "Revised / same fresh sample"),
    ]:
        metrics = read(DATA / "evaluation" / name / "metrics.json", {})
        if metrics:
            rows.append({
                "Condition": label,
                "Claims": metrics["sample_size"],
                "Accuracy": f"{100*metrics['accuracy_all_selected']:.2f}%",
                "Macro-F1": f"{100*metrics['macro_f1_all_selected']:.2f}%",
                "Coverage": f"{100*metrics['coverage']:.2f}%",
            })
    if rows:
        st.dataframe(rows, hide_index=True, use_container_width=True)
    else:
        st.info("No saved evaluation metrics found.")
    st.caption(
        "Classifier development experiments—not video-to-verdict accuracy. "
        "Only the two fresh-sample runs form a same-sample comparison."
    )
    st.stop()

st.html(
    f"""
<section class="clip-intro" aria-label="{APP_NAME}">
    <div class="clip-brand">{APP_NAME}</div>
    <h1>Check the claim<br>behind <span>the clip.</span></h1>
    <p>Upload a short health video and see which PubMed abstracts address its claims.</p>
</section>
"""
)
upload_column, sample_column = st.columns([2, 1], gap="large")
with upload_column, st.container(key="clip_upload_panel"):
    st.header("Upload a clip", anchor="check-a-video")
    upload = st.file_uploader(
        "Drag a video here or choose a file",
        type=["mp4", "webm", "mov", "mkv", "m4v", "avi"],
    )
    st.caption("Videos up to 5 minutes and 120 MiB.")
    with st.expander("Project files and run settings"):
        choices = []
        for base, kind in [
            (DATA / "raw/videos", "video"),
            (DATA / "processed/transcripts", "transcript"),
        ]:
            extensions = (
                {".json"} if kind == "transcript"
                else {".mp4", ".webm", ".mov", ".mkv", ".m4v", ".avi"}
            )
            if base.exists():
                choices.extend(
                    (p, kind) for p in sorted(base.iterdir())
                    if p.is_file() and p.suffix.lower() in extensions
                )

        selected = st.selectbox(
            "Use a project video or transcript",
            choices,
            index=None,
            format_func=lambda item: f"[{item[1]}] {item[0].name}",
        )
        email = st.text_input(
            "NCBI contact email", value=os.environ.get("NCBI_EMAIL", "")
        )
        budget = st.selectbox("New model-call budget", [6, 12, 24, 30], index=1)
    if upload:
        raw = upload.getvalue()
        if len(raw) > 120 * 1024 * 1024:
            st.error("Upload limit: 120 MiB.")
            st.stop()
        filename = (
            "upload-" + hashlib.sha256(raw).hexdigest()[:16]
            + Path(upload.name).suffix.lower()
        )
        source = DATA / "raw/ui-uploads" / filename
        source.parent.mkdir(parents=True, exist_ok=True)
        if not source.exists():
            source.write_bytes(raw)
        selected = (source, "video")

    if st.button(
        "Check video claims", type="primary", disabled=selected is None
    ):
        try:
            folder = DATA / "processed/web-runs" / (
                time.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
            )
            launch(selected[0], selected[1], folder, budget, email)
            st.rerun()
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            st.error(str(error))


with sample_column:
    st.html("""
<article class="clip-sample" aria-label="Example claim">
    <div class="clip-sample-label">Example claim</div>
    <blockquote>Mean systolic blood pressure <mark>fell over 20 weeks</mark> in a walking pilot.</blockquote>
    <div class="clip-sample-footer">
        <a href="https://pubmed.ncbi.nlm.nih.gov/37623330/" target="_blank" rel="noopener noreferrer">Read the PubMed abstract ↗</a>
        <small>Single-arm pilot with 21 participants</small>
    </div>
</article>
""")

# EVIDENCELENS_USABILITY_CONTROLS_V1
from evidencelens_controls import stage_navigation
stage = stage_navigation()
NAMES = {
    "Transcript": {"transcript.json"},
    "Claims": {"claims-draft.json"},
    "PubMed evidence": {"evidence-input.json", "retrieval-summary.json"},
    "Ranking": {
        "ranking-summary.json", "passage-ranking.json",
        "cross-encoder-ranking.json",
    },
    "Assessment": {
        "screening-snapshot.json", "assessment-draft.json",
        "review-record.json", "claim-requirements.json",
    },
    "Verdict & report": {
        "final-report.json", "final-report.md",
        "assessment-reviewed.json", "adjudication.json",
    },
}


@st.fragment(run_every=2)
def outputs():
    active = st.session_state.get("active_root")
    folder = Path(active) if active else None
    process = st.session_state.get("process")
    process_folder = st.session_state.get("process_folder")

    if process and process.poll() is not None:
        finished = Path(process_folder)
        job = read(jobfile(finished), {})
        report = read(finished / "final-report.json", {})
        complete = (
            process.returncode == 0
            and str(report.get("status", "")).startswith("complete")
        )
        job["status"] = (
            "finished" if complete
            else "paused" if process.returncode == 2 else "failed"
        )
        job["exit_code"] = process.returncode
        write(jobfile(finished), job)
        st.session_state.process = None

    job = {}
    report = {}
    if folder:
        report = read(folder / "final-report.json", {})
        job = read(jobfile(folder), {})
        st.caption(str(folder.relative_to(ROOT)))
        status = job.get("status") or report.get("status") or "Saved outputs"
        if status == "running" and not (
            st.session_state.get("process") and process_folder == str(folder)
        ):
            status = "previous_process_not_monitored"
        st.subheader("Run progress")
        st.write("Status:", status.replace("_", " "))
        if report.get("error"):
            st.warning(report["error"])

        if job and status not in (
            "running", "finished", "previous_process_not_monitored"
        ):
            if st.button("Resume selected web run"):
                try:
                    launch(
                        Path(job["source"]), job["kind"],
                        folder, budget, email, job,
                    )
                    st.rerun()
                except (
                    OSError, ValueError, subprocess.SubprocessError
                ) as error:
                    st.error(str(error))

    # EVIDENCELENS_SAVED_STAGES_V1
    if folder:
        from evidencelens_saved import render
        render(ROOT, folder, stage, job)
        return
    
    if stage == "Input":
        source = (
            Path(job["source"]) if folder and job.get("source")
            else selected[0] if selected and not folder else None
        )
        kind = (
            job.get("kind") if folder
            else selected[1] if selected else None
        )
        if source and source.exists():
            st.write(source.name)
            if kind == "video":
                st.video(str(source))
            else:
                st.json(read(source, {}), expanded=False)
        else:
            st.info(
                "Choose an input. A historical run's original input "
                "may be unavailable on this machine."
            )

    elif not folder:
        st.info("Run a selected input, or choose an existing saved run.")

    else:
        if stage == "Claims":
            document = read(folder / "claims-draft.json", {})
            claims = document.get("claims") or report.get("claims", [])
            for claim in claims:
                with st.container(border=True):
                    st.caption(claim.get("claim_id", "Claim"))
                    st.write(claim.get("claim_text", "See saved record"))
                    st.caption(
                        "Provisional extracted claim" if document
                        else "Claim from saved report"
                    )
                    st.json({
                        key: claim.get(key)
                        for key in ("exposure", "outcome", "context")
                    }, expanded=False)

        if stage == "Verdict & report":
            st.write(
                "Report status:",
                report.get("status", "No final report saved yet"),
            )
            for claim in report.get("claims", []):
                with st.container(border=True):
                    st.caption(claim.get("claim_id"))
                    st.write(claim.get("claim_text"))
                    st.write(
                        "Recorded result:",
                        claim.get("verdict") or claim.get("status")
                        or "No verdict",
                    )
                    st.caption(
                        "Review: " + str(
                            claim.get("review_method", "See saved report")
                        )
                    )
                    if claim.get("error"):
                        st.warning(claim["error"])
                    if claim.get("adjudication", {}).get("summary"):
                        st.write(claim["adjudication"]["summary"])

        files = [
            p for p in folder.rglob("*")
            if p.is_file()
            and p.name in NAMES.get(stage, set())
            and p.resolve().is_relative_to(folder.resolve())
        ]
        if not files:
            st.info(
                "No saved artifact for this stage yet. "
                "Missing output is not a scientific verdict."
            )

        for path in sorted(files):
            with st.expander(
                str(path.relative_to(folder)), expanded=len(files) == 1
            ):
                if path.stat().st_size > 3000000:
                    st.info(
                        "Preview limited to 3 MB. Inspect the complete "
                        "file in the project folder."
                    )
                    continue
                if path.suffix == ".md":
                    st.markdown(path.read_text())
                    continue

                value = read(path, {})
                if path.name == "transcript.json":
                    st.subheader("Spoken transcript")
                    st.write(value.get("text", ""))
                    st.write("OCR:", value.get("on_screen_text", []))

                evidence = (
                    [
                        item
                        for claim in value.get("claims", [])
                        for item in claim.get("evidence", [])
                        if isinstance(item, dict)
                    ] if isinstance(value, dict) else []
                )
                if evidence:
                    st.caption(
                        f"{len(evidence)} candidates; up to 10 displayed. "
                        "Full JSON follows."
                    )
                    for item in evidence[:10]:
                        st.write(item.get("title", "PubMed record"))
                        st.caption("PMID " + str(item.get("pmid", "")))
                        st.write(
                            item.get("abstract") or item.get("text")
                            or "No abstract"
                        )
                st.json(value, expanded=False)

    if folder and job.get("log"):
        with st.expander("Live runner log", expanded=True):
            path = Path(job["log"])
            if path.exists():
                with path.open("rb") as handle:
                    handle.seek(max(0, path.stat().st_size - 32000))
                    st.code(
                        handle.read().decode(errors="replace"),
                        language=None,
                    )

    st.caption(
        "Saved outputs are not automatically approved conclusions. "
        "The existing runner controls review gates and attempt histories."
    )


outputs()
