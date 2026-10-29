# EVIDENCELENS_FILE_CONTROLS_V1
from evidencelens_controls import choose_artifact, download_artifact
"""Read-only explorer for saved workflow stages."""
import hashlib
import json
import re
from pathlib import Path
import streamlit as st

LIMIT = 5_000_000

NAMES = {
    "Transcript": {"transcript.json"},
    "Claims": {"claims-draft.json", "worklist.json"},
    "PubMed evidence": {
        "evidence-input.json", "verification-review-bundle.json",
        "source-provenance.json", "sources.json"
    },
    "Ranking": {
        "ranking-summary.json", "passage-ranking.json",
        "cross-encoder-ranking.json", "ranking-comparison-review.json"
    },
    "Assessment": {
        "assessment-draft.json", "assessment-reviewed.json",
        "review-record.json", "provenance.json",
        "review-provenance.json", "verification.json",
        "verification-assisted.json", "screening-snapshot.json",
        "relevance-screen.json", "source-review.json",
        "source-roles.json", "claim-requirements.json"
    },
    "Verdict & report": {
        "final-report.json", "final-report.md",
        "adjudication.json", "workflow-summary.json"
    },
}

KNOWN = set().union(*NAMES.values())
SIDECARS = {
    "provenance.json", "source-provenance.json",
    "review-provenance.json", "review-record.json",
    "assessment-draft.json"
}

def load(path):
    try:
        value = (
            json.loads(path.read_text(encoding="utf-8"))
            if path.suffix == ".json" and path.stat().st_size <= LIMIT
            else {}
        )
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}

def ids(value):
    if isinstance(value, dict):
        result = {str(value["claim_id"])} if value.get("claim_id") else set()
        return result.union(*(ids(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(ids(v) for v in value))
    return set()

def references(value):
    if isinstance(value, dict):
        for key, item in value.items():
            is_path = (
                key in (
                    "path", "source", "transcript", "claims_file",
                    "assessment", "worklist", "input"
                )
                or key.endswith(("_path", "_file", "_report", "_summary"))
            )
            if isinstance(item, str) and is_path:
                expected = (
                    value.get("sha256") if key == "path"
                    else value.get(
                        key + "_sha256",
                        value.get(key.removesuffix("_path") + "_sha256")
                    )
                )
                yield item, expected
            elif key == "candidate_reports" and isinstance(item, list):
                for name in item:
                    if isinstance(name, str):
                        yield name, None
            else:
                yield from references(item)
    elif isinstance(value, list):
        for item in value:
            yield from references(item)

def resolve(root, parent, name):
    if not isinstance(name, str) or len(name) > 4096 or "://" in name:
        return None
    name = name.replace("\\", "/")
    candidates = (
        [Path(name)] if Path(name).is_absolute()
        else [parent / name, root / name]
    )
    if "/data/" in name:
        candidates.append(root / "data" / name.split("/data/", 1)[1])
    for path in candidates:
        path = path.resolve()
        if path.is_relative_to((root / "data").resolve()) and path.is_file():
            return path
    return None

@st.cache_data(ttl=30, show_spinner=False)
def related_catalog(root_name):
    root = Path(root_name)
    result = []
    for path in (root / "data").rglob("*.json"):
        if not path.resolve().is_relative_to((root / "data").resolve()):
            continue
        if (
            path.name in KNOWN
            or path.parent.name in ("claims", "transcripts", "evidence")
        ):
            result.append((str(path.resolve()), ids(load(path))))
    return result

def collect(root, folder, job):
    root, folder = root.resolve(), folder.resolve()
    report = load(folder / "final-report.json")
    wanted = ids(report)
    found, blocked, warnings, queue = {}, set(), [], []

    def add(path, association, expected=None):
        if not path or not path.is_relative_to((root / "data").resolve()):
            return
        if expected:
            valid = re.fullmatch(r"[a-fA-F0-9]{64}", str(expected))
            if (
                not valid
                or hashlib.sha256(path.read_bytes()).hexdigest().lower()
                != str(expected).lower()
            ):
                warnings.append(
                    "Reference hash mismatch: " + str(path.relative_to(root))
                )
                blocked.add(path)
                found.pop(path, None)
                return
        if path not in found and path not in blocked:
            found[path] = association
            if path.suffix == ".json":
                queue.append(path)

    for path in folder.rglob("*"):
        if path.is_file() and path.name in KNOWN:
            add(path.resolve(), "Within selected run")

    for name, expected in references(job):
        add(resolve(root, folder, name), "Recorded web input", expected)

    for path in (
        folder / "state.json",
        folder / "controller/workflow-summary.json"
    ):
        if (
            path.is_file()
            and path.resolve().is_relative_to((root / "data").resolve())
        ):
            queue.append(path.resolve())

    visited = set()
    while queue and len(visited) < 160:
        path = queue.pop(0)
        if path in visited or path in blocked:
            continue
        visited.add(path)

        for name, expected in references(load(path)):
            linked = resolve(root, path.parent, name)
            if linked:
                relation = "Referenced artifact"
                if expected:
                    relation += " / hash checked"
                add(linked, relation, expected)

                if linked.suffix == ".json" and linked not in blocked:
                    for basename in SIDECARS:
                        neighbor = linked.with_name(basename)
                        if neighbor.is_file():
                            neighbor_ids = ids(load(neighbor))
                            if not neighbor_ids or neighbor_ids & wanted:
                                add(
                                    neighbor.resolve(),
                                    "Supporting file beside referenced artifact"
                                )

    for name, claim_ids in related_catalog(str(root)):
        path = Path(name)
        if (
            wanted and wanted & claim_ids
            and path.name not in (
                "final-report.json", "workflow-summary.json", "adjudication.json"
            )
        ):
            if path.parent.name in ("claims", "evidence") or path.name in KNOWN:
                if path not in found and path not in blocked:
                    found[path] = (
                        "Related project artifact / claim ID match; "
                        "not verified as this run"
                    )

    videos = {
        re.sub(r"-c\d+$", "", cid)
        for cid in wanted
        if re.fullmatch(r"[A-Za-z0-9_-]+", cid)
    }
    for video in videos:
        path = root / "data/processed/transcripts" / (video + ".json")
        if (
            path.is_file()
            and path.resolve().is_relative_to((root / "data").resolve())
        ):
            found.setdefault(
                path.resolve(),
                "Related transcript / filename match; not verified as this run"
            )
        for path in (root / "data/raw/videos").glob(video + ".*"):
            if (
                path.resolve().is_relative_to((root / "data").resolve())
                and path.suffix.lower() in (
                    ".webm", ".mp4", ".mov", ".mkv", ".avi", ".m4v"
                )
            ):
                found.setdefault(
                    path.resolve(),
                    "Related video / filename match; not verified as this run"
                )

    return (
        report, wanted,
        {p: a for p, a in found.items() if p not in blocked},
        sorted(set(warnings))
    )

def belongs(path, value, stage, folder):
    if stage == "Input":
        return path.suffix.lower() in (
            ".webm", ".mp4", ".mov", ".mkv", ".avi", ".m4v"
        )
    if stage == "Transcript":
        return path.name == "transcript.json" or path.parent.name == "transcripts"
    if stage == "Claims":
        return path.name in NAMES[stage] or path.parent.name == "claims"
    if stage == "PubMed evidence":
        return (
            path.name in NAMES[stage]
            or path.parent.name == "evidence"
            or bool(
                value.get("sources") or value.get("articles")
                or any(
                    isinstance(c, dict) and c.get("evidence")
                    for c in value.get("claims", [])
                )
            )
        )
    if stage == "Ranking":
        return (
            path.name in NAMES[stage]
            or "ranking" in path.name
            or "cross-encoder" in path.name
        )
    if stage == "Assessment":
        return (
            path.name in NAMES[stage]
            or bool(value.get("criteria") or value.get("verification"))
        )
    return (
        path.parent == folder
        and path.name in ("final-report.json", "final-report.md")
    )

def render(root, folder, stage, job):
    root, folder = root.resolve(), folder.resolve()
    report, wanted, found, warnings = collect(root, folder, job)

    scope = report.get("stage_scope") or report.get("scope")
    if scope:
        st.caption("Saved run scope: " + str(scope))
    for warning in warnings:
        st.warning(warning + ". This file is excluded from the viewer.")

    st.caption(
        "Files can be inside this run, explicitly referenced, or related by "
        "claim ID/filename. Related project files are not proof that this "
        "run executed that stage."
    )

    options = [
        (p, relation) for p, relation in found.items()
        if belongs(p, load(p), stage, folder)
    ]
    options.sort(
        key=lambda row: (row[1].startswith("Related"), str(row[0]))
    )

    if stage == "Claims" and not options:
        st.info(
            "Showing claim records saved in the report; "
            "the original extraction file is not linked."
        )
        for item in report.get("claims", []):
            st.json(item.get("claim", item), expanded=False)

    elif not options:
        st.info(
            "No saved file found for this stage. "
            "Nothing is generated when browsing saved runs."
        )
        if stage == "Input":
            st.caption(
                "Transcript-only inputs may have no saved video. "
                "Open Transcript to inspect the available text."
            )

    else:
        path, relation = choose_artifact(stage, options, folder, root)
        st.caption(relation)
        download_artifact(path, root)

        if stage == "Input":
            st.video(str(path))
        elif path.stat().st_size > LIMIT:
            st.info(
                "This file exceeds the 5 MB preview limit. "
                "The complete file remains in your project."
            )
        elif path.suffix == ".md":
            st.markdown(path.read_text(encoding="utf-8"))
        else:
            doc = load(path)

            if stage == "Transcript":
                st.subheader("Spoken transcript")
                st.write(
                    doc.get("text") or doc.get("transcript")
                    or doc.get("segments") or "See saved JSON below."
                )
                if doc.get("on_screen_text"):
                    st.subheader("On-screen text / OCR")
                    st.json(doc["on_screen_text"], expanded=False)

            if stage == "Claims":
                for row in doc.get("claims", []):
                    claim = row.get("claim", row)
                    cid = claim.get("claim_id", row.get("claim_id"))
                    if wanted and cid not in wanted:
                        continue
                    with st.container(border=True):
                        st.caption(cid or "Saved claim")
                        st.write(
                            claim.get("claim_text", row.get("claim_text", ""))
                        )
                        st.json({
                            k: claim.get(k)
                            for k in ("exposure", "outcome", "context")
                        }, expanded=False)

            if stage == "PubMed evidence":
                sources = doc.get("sources") or doc.get("articles") or {}
                rows = (
                    list(sources.items()) if isinstance(sources, dict)
                    else list(enumerate(sources))
                )
                for claim in doc.get("claims", []):
                    if wanted and claim.get("claim_id") not in wanted:
                        continue
                    rows += [
                        (item.get("pmid", ""), item)
                        for item in claim.get("evidence", [])
                        if isinstance(item, dict)
                    ]
                st.caption(
                    "Saved source text may be a selected assessment pool "
                    "rather than the full retrieval pool."
                )
                for sid, item in rows:
                    if not isinstance(item, dict):
                        continue
                    meta = item.get("metadata") or {}
                    pmid = str(
                        item.get("pmid") or meta.get("pmid")
                        or str(sid).removeprefix("PMID:")
                    )
                    title = item.get("title") or meta.get("title") or sid
                    with st.expander(str(title)):
                        if pmid.isdigit():
                            st.markdown(
                                "[Open PubMed record]"
                                "(https://pubmed.ncbi.nlm.nih.gov/" + pmid + "/)"
                            )
                        st.write(
                            item.get("abstract") or item.get("text")
                            or "Full source text is not saved in this record."
                        )

            if stage == "Ranking" and isinstance(doc.get("ranking"), list):
                st.dataframe([
                    {
                        k: row.get(k)
                        for k in (
                            "pmid", "title", "passage_score",
                            "cross_encoder_score", "score"
                        )
                        if k in row
                    }
                    for row in doc["ranking"] if isinstance(row, dict)
                ], hide_index=True)
                st.caption(
                    "Ranking scores indicate relevance, not truth probabilities."
                )

            if stage == "Assessment":
                for criterion in doc.get("criteria", []):
                    title = criterion.get(
                        "wording", criterion.get("criterion_id", "Criterion")
                    )
                    with st.expander(str(title)):
                        st.write(
                            "Conclusion:",
                            criterion.get("conclusion", "See saved record")
                        )
                        st.write(criterion.get("rationale", ""))
                        for citation in criterion.get("citations", []):
                            st.caption(citation.get("source_id", "Source"))
                            st.write(citation.get("quote", ""))

            st.subheader("Saved JSON record")
            st.json(doc, expanded=False)

    if stage == "Verdict & report":
        st.write("Report status:", report.get("status", "See saved report"))

    if job.get("log"):
        log = resolve(root, folder, job["log"])
        if log:
            with st.expander("Live runner log"):
                with log.open("rb") as handle:
                    handle.seek(max(0, log.stat().st_size - 32000))
                    st.code(
                        handle.read().decode(errors="replace"),
                        language=None
                    )
