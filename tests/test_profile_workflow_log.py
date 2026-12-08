"""Regression tests for the zero-dependency workflow latency analyzer."""
import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "profile_workflow_log.py"
spec = importlib.util.spec_from_file_location("profile_workflow_log", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_measures_existing_progress_lines():
    totals, stopped, starts = module.analyze([
        "[15:12:00] START: Prepare transcript | reading supplied transcript",
        "[15:12:01] READY: transcript | /tmp/transcript.json | 1.2s",
        "[15:12:04] READY: 2 provisional claims | 3.5s",
        "[15:12:10] RETURNED: Plan queries and retrieve PubMed articles | video-c001 | status=ok | 6.4s",
        "[15:12:18] RETURNED: Plan queries and retrieve PubMed articles | video-c002 | status=ok | 7.1s",
    ])
    assert starts == 1
    assert not stopped
    assert totals["Prepare transcript"]["seconds"] == 1.2
    assert totals["Extract provisional claims"]["calls"] == 1
    assert totals["Plan queries and retrieve PubMed articles"]["calls"] == 2
    assert totals["Plan queries and retrieve PubMed articles"]["seconds"] == 13.5


def test_stopped_and_unrelated_logs_do_not_count_as_success():
    totals, stopped, starts = module.analyze([
        "[10:00:00] START: Critical review and acceptance checks | c001",
        "[10:00:08] STOPPED: Critical review and acceptance checks | c001 | Pending: budget",
        "STATUS: paused | NEW MODEL ATTEMPTS: 2",
        "not a timing line | 3.0s",
    ])
    assert totals == {}
    assert starts == 1
    assert len(stopped) == 1
