"""Summarize stage latency from scripts/run_video.py console logs.

Usage:
    python scripts/run_video.py ... 2>&1 | tee run.log
    python scripts/profile_workflow_log.py run.log

Only lines containing successful stage completion and elapsed time are counted.
No model calls, dependencies, or changes to production workflow are required.
"""
import argparse
from collections import defaultdict
from pathlib import Path
import re

# run_video.py _with_progress logs:
# [12:34:56] READY: transcript | /path/transcript.json | 3.2s
# [12:34:56] RETURNED: Plan queries and retrieve PubMed articles | claim | status=... | 6.4s
_COMPLETED = re.compile(r"^\[\d\d:\d\d:\d\d\] (?:READY|RETURNED): (.+?)\s*\|\s*(\d+(?:\.\d+)?)s\s*$")
_STARTED = re.compile(r"^\[\d\d:\d\d:\d\d\] START: (.+)$")
_STOPPED = re.compile(r"^\[\d\d:\d\d:\d\d\] STOPPED: (.+)$")

# READY logs do not include the wrapper's full label; normalize them.
_READY_STAGE = {"transcript": "Prepare transcript"}


def stage_of(message):
    """Remove per-claim and status metadata without losing stage names."""
    prefix = message.split(" | ", 1)[0].strip()
    if prefix.startswith("transcript"):
        return _READY_STAGE["transcript"]
    if prefix.endswith(" provisional claims"):
        return "Extract provisional claims"
    return prefix


def analyze(lines):
    totals = defaultdict(lambda: {"calls": 0, "seconds": 0.0, "max_seconds": 0.0})
    stopped = []
    starts = 0
    for line in lines:
        line = line.strip()
        m = _COMPLETED.match(line)
        if m:
            stage = stage_of(m.group(1))
            seconds = float(m.group(2))
            value = totals[stage]
            value["calls"] += 1
            value["seconds"] += seconds
            value["max_seconds"] = max(value["max_seconds"], seconds)
        elif (m := _STOPPED.match(line)):
            stopped.append(m.group(1))
        elif _STARTED.match(line):
            starts += 1
    return dict(totals), stopped, starts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path, help="Saved stdout/stderr log from run_video.py")
    args = parser.parse_args(argv)
    with args.log.open(encoding="utf-8", errors="replace") as handle:
        totals, stopped, starts = analyze(handle)
    if not totals:
        print("No completed stage timings found. Capture output from run_video.py using tee.")
        return 1
    print(f"{'Stage':48} {'Calls':>5} {'Total(s)':>10} {'Max(s)':>9}")
    print("-" * 77)
    for stage, value in sorted(totals.items(), key=lambda pair: -pair[1]["seconds"]):
        print(f"{stage[:48]:48} {value['calls']:5d} {value['seconds']:10.1f} {value['max_seconds']:9.1f}")
    print(f"\nCompleted timed stages: {sum(v['calls'] for v in totals.values())}; starts: {starts}; stopped: {len(stopped)}")
    if stopped:
        print("Warning: stopped stages are excluded from elapsed totals:")
        for stage in stopped:
            print("  - " + stage)
    print("Note: nested stages overlap; stage totals must NOT be summed as end-to-end latency.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
