"""Present saved results. No inference or data edits."""
import json
from collections import Counter
from pathlib import Path
import streamlit as st

def read(path):
    try:
        value = (
            json.loads(path.read_text(encoding="utf-8"))
            if path.stat().st_size <= 5_000_000 else {}
        )
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}

def pct(value):
    if isinstance(value, (int, float)) and 0 <= value <= 1:
        return f"{100 * value:.2f}%"
    return "Unavailable"

def disposition(row):
    if row.get("disposition") == "abstained":
        return "Abstained"
    if row.get("verdict"):
        return "Adjudicated"
    return "Pending / review required"

def paired(a, b):
    sa, sb = read(a / "sample.json"), read(b / "sample.json")
    ta, tb = read(a / "state.json"), read(b / "state.json")
    if not sa.get("rows") or not sb.get("rows"):
        return False
    ra = {str(r.get("id")): r for r in sa["rows"]}
    rb = {str(r.get("id")): r for r in sb["rows"]}
    ba, bb = ta.get("binding", {}), tb.get("binding", {})
    return (
        len(ra) == len(sa["rows"])
        and len(rb) == len(sb["rows"])
        and ra == rb
        and sa.get("binding") == ba
        and sb.get("binding") == bb
        and all(
            ba.get(k) and ba.get(k) == bb.get(k)
            for k in ("dataset_sha256", "model", "digest")
        )
    )

def open_run(folder):
    st.session_state.active_root = str(folder)
    st.session_state.run_choice = folder
    st.session_state.el_website_view = "Implementation"
    st.session_state.el_pipeline_stage = "Verdict & report"

def render(root):
    root = Path(root).resolve()
    st.header("Results / recorded findings")
    st.caption(
        "Saved workflow outcomes and classifier experiments. "
        "Opening this page makes no model calls."
    )

    st.subheader("1 / Video-claim workflow")
    reports = []
    for base in (root / "data/processed", root / "data/experiments"):
        if base.exists():
            reports += [
                p.resolve() for p in base.rglob("final-report.json")
                if p.resolve().is_relative_to((root / "data").resolve())
            ]

    preferred = (
        root / "data/processed/reviewed-release-v1/final-report.json"
    )
    reports = sorted(
        set(reports), key=lambda p: (p != preferred, str(p))
    )

    if reports:
        chosen = st.selectbox(
            "Workflow results to present",
            reports,
            format_func=lambda p: str(p.parent.relative_to(root)),
            key="el_results_report"
        )
        report = read(chosen)
        claims = [
            c for c in report.get("claims", [])
            if isinstance(c, dict)
        ]
        counts = Counter(disposition(c) for c in claims)
        columns = st.columns(4)

        labels = (
            "Claims", "Adjudicated", "Abstained", "Pending / review"
        )
        values = (
            len(claims), counts["Adjudicated"],
            counts["Abstained"], counts["Pending / review required"]
        )
        for column, label, value in zip(columns, labels, values):
            column.metric(label, value)

        st.write(
            "Recorded workflow status:",
            report.get("status", "Not specified")
        )
        st.caption(str(
            report.get("stage_scope") or report.get("scope")
            or "Scope: see saved report and assessment records."
        ))

        st.dataframe([
            {
                "Claim ID": c.get("claim_id"),
                "Claim": (
                    c.get("claim_text")
                    or c.get("claim", {}).get("claim_text")
                ),
                "Disposition": disposition(c),
                "Medical verdict": c.get("verdict") or "Not assigned"
            }
            for c in claims
        ], hide_index=True, use_container_width=True)

        st.caption(
            "Insufficient evidence concerns the appraised sources; "
            "it does not mean false. Abstained and pending claims have "
            "no medical verdict. Model/assisted review is not "
            "independent expert validation."
        )
        st.button(
            "Inspect this run and its evidence →",
            on_click=open_run,
            args=(chosen.parent,),
            key="el_results_inspect"
        )

        markdown = chosen.with_suffix(".md")
        if markdown.is_file() and markdown.stat().st_size <= 5_000_000:
            with st.expander("Read the complete workflow report"):
                st.markdown(markdown.read_text(encoding="utf-8"))
            st.download_button(
                "Download workflow report",
                markdown.read_bytes(),
                file_name="workflow-results.md",
                mime="text/markdown",
                key="el_results_workflow_download"
            )
    else:
        st.info(
            "No saved workflow report found. "
            "No replacement results are generated."
        )

    st.divider()
    st.subheader("2 / HealthFC classifier evaluation")
    st.caption(
        "English claim + dataset-selected evidence → local model "
        "prediction → reference-label scoring. This is separate "
        "from video extraction and PubMed retrieval."
    )

    runs = [
        ("healthfc-local-pilot-v1", "Original prompt / initial sample"),
        ("healthfc-baseline-fresh-v1", "Original prompt / fresh sample"),
        ("healthfc-local-pilot-v2", "Revised prompt / fresh sample")
    ]
    evaluations = []
    for directory, label in runs:
        folder = root / "data/evaluation" / directory
        metrics = read(folder / "metrics.json")
        if metrics:
            evaluations.append((folder, label, metrics))

    if evaluations:
        st.dataframe([
            {
                "Experiment": label,
                "Sample": m.get("sample_size"),
                "Accuracy": pct(m.get("accuracy_all_selected")),
                "Macro F1": pct(m.get("macro_f1_all_selected")),
                "Prediction coverage": pct(m.get("coverage")),
                "State": (
                    "Completed" if m.get("final") is True
                    else "Provisional"
                )
            }
            for _, label, m in evaluations
        ], hide_index=True, use_container_width=True)

        folder, label, m = st.selectbox(
            "Inspect an evaluation",
            evaluations,
            format_func=lambda item: item[1],
            key="el_results_evaluation"
        )

        a, b, c = st.columns(3)
        a.metric("Accuracy", pct(m.get("accuracy_all_selected")))
        b.metric("Macro F1", pct(m.get("macro_f1_all_selected")))
        c.metric("Prediction coverage", pct(m.get("coverage")))

        st.caption(
            "100% prediction coverage means every selected example "
            "received a valid prediction. It does not mean every "
            "prediction was correct."
        )

        classes = m.get("per_class", {})
        if classes:
            st.write("Performance by reference class")
            st.dataframe([
                {
                    "Class": name,
                    "Precision": pct(values.get("precision")),
                    "Recall": pct(values.get("recall")),
                    "F1": pct(values.get("f1")),
                    "Examples": values.get("support")
                }
                for name, values in classes.items()
            ], hide_index=True, use_container_width=True)

        matrix = m.get("confusion_matrix", [])
        labels = m.get("rows", [])
        columns = m.get("columns", [])
        if (
            matrix and len(matrix) == len(labels)
            and all(len(row) == len(columns) for row in matrix)
        ):
            st.write(
                "Confusion matrix / reference rows → predicted columns"
            )
            st.dataframe([
                dict(
                    {"Reference": name},
                    **dict(zip(columns, row))
                )
                for name, row in zip(labels, matrix)
            ], hide_index=True, use_container_width=True)

        st.caption(
            "Metric source: "
            + str((folder / "metrics.json").relative_to(root))
        )
        st.download_button(
            "Download evaluation metrics",
            (folder / "metrics.json").read_bytes(),
            file_name=folder.name + "-metrics.json",
            mime="application/json",
            key="el_results_metrics_download"
        )

        fresh = root / "data/evaluation/healthfc-baseline-fresh-v1"
        revised = root / "data/evaluation/healthfc-local-pilot-v2"
        ma, mb = read(fresh / "metrics.json"), read(revised / "metrics.json")

        if ma and mb:
            if paired(fresh, revised):
                st.write(
                    "Comparison check: the two fresh-sample runs have "
                    "matching examples, evidence, reference labels, "
                    "dataset hash and model digest."
                )
                scores = [
                    ma.get("accuracy_all_selected"),
                    ma.get("macro_f1_all_selected"),
                    mb.get("accuracy_all_selected"),
                    mb.get("macro_f1_all_selected")
                ]
                valid = all(
                    isinstance(v, (int, float)) and 0 <= v <= 1
                    for v in scores
                )
                if valid and ma.get("final") and mb.get("final"):
                    if scores[2] < scores[0] and scores[3] < scores[1]:
                        st.write(
                            "Observed finding: the revised prompt scored "
                            "lower on both accuracy and macro F1. Retain "
                            "the original prompt; improvement was not "
                            "demonstrated on this sample."
                        )
                    else:
                        st.write(
                            "Compare the two fresh-sample rows above. "
                            "This small experiment does not establish "
                            "statistical significance."
                        )
            else:
                st.caption(
                    "Sample/model pairing could not be verified from "
                    "the local sample and state files. Treat the "
                    "displayed scores as separate saved runs."
                )

        st.caption(
            "The initial sample is separate from the fresh sample. "
            "Do not interpret their score differences as a prompt improvement."
        )
    else:
        st.info("No saved HealthFC metrics found under data/evaluation.")

    diagnostic = read(
        root / "data/diagnostics/source-fidelity-local-v1/diagnostic.json"
    )
    if diagnostic:
        st.divider()
        st.subheader("3 / Source-interpretation diagnostic")
        a, b, c = st.columns(3)
        a.metric("Planned checks", diagnostic.get("planned", "Unavailable"))
        b.metric("Completed", diagnostic.get("completed", "Unavailable"))
        c.metric("Passed", diagnostic.get("passed", "Unavailable"))
        st.caption(str(
            diagnostic.get("scope")
            or "Small development diagnostic; not clinical or end-to-end accuracy."
        ))
        with st.expander("Inspect diagnostic answers"):
            st.dataframe([
                {
                    "Case": key,
                    "PMID": value.get("pmid"),
                    "Question": value.get("question"),
                    "Answer": value.get("answer"),
                    "Reference": value.get("gold_answer"),
                    "Passed": value.get("passed"),
                    "Status": value.get("status")
                }
                for key, value in diagnostic.get("results", {}).items()
            ], hide_index=True, use_container_width=True)

    st.divider()
    st.subheader("Interpretation and limits")
    st.markdown(
        "- Workflow outcomes describe the supplied reviewed evidence.\n"
        "- HealthFC scores measure evidence-provided classification, "
        "not end-to-end video accuracy.\n"
        "- These are small development samples, "
        "not an official benchmark split.\n"
        "- Dataset-selected evidence may contain verdict cues; "
        "training-data overlap has not been assessed.\n"
        "- HealthFC was used for evaluation, not model training "
        "or evidence for video claims."
    )
    st.caption(
        "HealthFC: Vladika, Schneider and Matthes (2024), "
        "LREC-COLING, pp. 8095–8107. Dataset attribution: "
        "Medizin-transparent authors and University for Continuing "
        "Education Krems. CC BY-NC-ND 4.0."
    )
    st.markdown(
        "[HealthFC dataset documentation]"
        "(https://github.com/jvladika/HealthFC)"
    )
