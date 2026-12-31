"""Regression tests from the fitness-01 run. No model or network is used."""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import extract_claims as ex
import run_video

SLEEP = ("Sleep is extremely underrated. Six to eight hours, you need to find a way to get that in, "
         "because it's also going to hamper with your productivity.")
TIPS = ("Can you share five practical tips? Number one, lift weights. Number two, understand how much "
        "muscle you have. " + SLEEP + " And number five, mental health is real.")


def test_numbered_tips_are_separated_and_question_skipped():
    parts = ex.split_items(TIPS)
    assert len(parts) == 3 and parts[0] == "Number one, lift weights."
    assert all("?" not in p for p in parts)


def test_unnumbered_passage_is_unchanged():
    assert ex.split_items(SLEEP) == [SLEEP]


def test_wrapper_claim_is_removed():
    rows = [{"claim_text": t} for t in (TIPS, "lift weights", SLEEP)]
    assert [r["claim_text"] for r in ex.drop_containers(rows)] == ["lift weights", SLEEP]


def test_clarification_has_reason_time_and_run_still_completes(tmp_path):
    runner = object.__new__(run_video.Runner)
    runner.folder, runner.ex = tmp_path, ex
    runner.rt = NS(_generic_outcome=lambda o: False, exploratory_outcome_plan=lambda c: None)
    claim = {"claim_id": "v-c001", "claim_text": "lift weights.", "exposure": "lift weights", "outcome": None}
    row = runner.claim(claim, {}, {})
    assert "No health effect" in row["clarification_reason"] and "error" not in row
    run_video.write(tmp_path / "transcript.json",
                    {"segments": [{"text": "Number one, lift weights.", "start": 4.0, "end": 6.5}]})
    runner.state, runner.remaining, runner.save = {"claims": [row]}, [24], lambda: None
    runner.a = NS(max_new_calls=24, open_report=False)
    assert runner.report() == 0
    saved = run_video.read(tmp_path / "final-report.json")
    assert saved["status"] == "complete_with_evidence_limits"
    assert saved["claims"][0]["source_time"] == {"start": 4.0, "end": 6.5}
