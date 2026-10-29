"""Navigation and file actions only. No model calls."""
import hashlib
import streamlit as st

STAGES = [
    "Input", "Transcript", "Claims", "PubMed evidence",
    "Ranking", "Assessment", "Verdict & report"
]
STAGE_KEY = "el_pipeline_stage"

def go_stage(value):
    st.session_state[STAGE_KEY] = value

def refresh_files():
    from evidencelens_saved import related_catalog
    related_catalog.clear()

def stage_navigation():
    current = st.session_state.get(STAGE_KEY, STAGES[0])
    if current not in STAGES:
        st.session_state[STAGE_KEY] = STAGES[0]

    stage = st.radio(
        "Pipeline output", STAGES,
        horizontal=True, key=STAGE_KEY
    )
    index = STAGES.index(stage)
    st.caption(f"Stage {index + 1} of {len(STAGES)} / {stage}")

    previous, following, report, refresh = st.columns(4)

    previous.button(
        "← Previous stage",
        disabled=index == 0,
        on_click=go_stage,
        args=(STAGES[max(0, index - 1)],),
        use_container_width=True
    )
    following.button(
        "Next stage →",
        disabled=index == len(STAGES) - 1,
        on_click=go_stage,
        args=(STAGES[min(len(STAGES) - 1, index + 1)],),
        use_container_width=True
    )
    report.button(
        "Open final report",
        on_click=go_stage,
        args=(STAGES[-1],),
        use_container_width=True
    )
    refresh.button(
        "Refresh files",
        on_click=refresh_files,
        help="Reload saved file listings. Makes no model calls.",
        use_container_width=True
    )
    return stage

def position(options, value):
    try:
        return options.index(value)
    except ValueError:
        return 0

def move_file(key, options, offset):
    index = position(options, st.session_state.get(key))
    index = max(0, min(len(options) - 1, index + offset))
    st.session_state[key] = options[index]

def choose_artifact(stage, options, folder, root):
    if stage == "Verdict & report":
        options = sorted(
            options, key=lambda row: row[0].suffix != ".md"
        )

    key = "stage-file-" + stage + str(folder)
    if key in st.session_state and st.session_state[key] not in options:
        del st.session_state[key]

    def label(row):
        path = row[0]
        return path.name + " / " + str(path.parent.relative_to(root))

    selected = st.selectbox(
        "Saved " + stage.lower() + " artifact",
        options, format_func=label, key=key
    )
    index = position(options, selected)
    left, middle, right = st.columns([1, 2, 1])

    left.button(
        "← Previous file",
        key="previous-" + key,
        disabled=index == 0,
        on_click=move_file,
        args=(key, options, -1),
        use_container_width=True
    )
    middle.caption(f"File {index + 1} of {len(options)}")
    right.button(
        "Next file →",
        key="next-" + key,
        disabled=index == len(options) - 1,
        on_click=move_file,
        args=(key, options, 1),
        use_container_width=True
    )
    return selected

def download_artifact(path, root):
    if path.stat().st_size <= 10_000_000:
        suffix = path.suffix.lower().lstrip(".")
        mime = {
            "json": "application/json",
            "md": "text/markdown",
            "txt": "text/plain"
        }.get(suffix, "application/octet-stream")

        st.download_button(
            "Download this file",
            data=path.read_bytes(),
            file_name=path.name,
            mime=mime,
            key="el-download-" + hashlib.sha256(
                str(path).encode()
            ).hexdigest()[:20]
        )

    with st.expander("File location"):
        st.caption("Use the copy icon to copy this path.")
        st.code(str(path.relative_to(root)), language=None)
