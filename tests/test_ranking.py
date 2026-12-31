"""Ranking and wording regressions. Sample text, no model or network."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import claim_reference as ref
import select_screening_sources as sel


def job(name, rank, text):
    return {"pmid": name, "source": {"text": text, "metadata": {"ranking_positions": {"cross_encoder": rank}}}}


def test_measured_study_outranks_slogan():
    claim = {"claim_text": "x", "exposure": "walking", "outcome": "improves mood", "context": None}
    jobs = [job("editorial", 1, "Walking matters. Mood is important."),
            job("trial", 9, "Results: daily walking improved mood in participants.")]
    assert [j["pmid"] for j in sel.screen_shortlist(claim, jobs, 2)] == ["trial", "editorial"]


def test_explaining_a_gap_is_not_strengthening():
    claim = "Six to eight hours of sleep affects productivity."
    for fine in ("Evidence lacks support for eight hours as optimal.", "Optimality was not established.",
                 "Whether this is ideal is unclear."):
        assert ref.unstated_strength(claim, [fine]) == []
    for strong in ("Eight hours is optimal.", "It is not risky, but it maximizes output.",
                   "Not only optimal but common."):
        assert ref.unstated_strength(claim, [strong])
