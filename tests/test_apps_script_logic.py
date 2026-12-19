"""Apps Script logic (apps_script/Logic.gs) against DuckDB: C03-T09 reconciliation, run in Node.

Sheets and Looker only re-aggregate what Logic.gs builds, so the weekly rows it produces must equal the
DuckDB reference views (vw_kpi_agent_week, vw_kpi_team_week) within the spec §7 threshold (0.01 absolute
on ratios, identical counts and sums). Skipped when Node.js is not installed.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

NODE = shutil.which("node")
HERE = Path(__file__).parent / "apps_script"
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js not installed")

MEASURES = ["logged_sec", "productive_sec", "calls_handled", "call_handle_sec", "tickets_touched", "ticket_replies",
            "tickets_solved", "contacts", "interactions", "csat_responses", "csat_satisfied", "qa_evaluations",
            "qa_score_sum", "qa_critical_fails"]
RATIOS = {"cph": "cph", "aht_sec": "aht_sec", "csat_pct": "csat_pct", "qa_score": "qa_score"}


def test_node_unit_tests_pass():
    result = subprocess.run([NODE, "--test", str(HERE / "logic.test.mjs")], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-1000:]


@pytest.fixture(scope="module")
def weekly(run):
    out = subprocess.run([NODE, str(HERE / "export_weekly.mjs"), str(run.out)], capture_output=True, text=True,
                         timeout=120, check=True, encoding="utf-8")
    return json.loads(out.stdout)


def _compare(rows, ref, keys):
    assert len(rows) == len(ref), "row counts differ"
    got = {tuple(r[k] for k in keys): r for r in rows}
    for _, want in ref.iterrows():
        g = got[tuple(want[k] for k in keys)]
        for m in MEASURES:
            assert g[m] == want[m], (keys, m)
        for k in RATIOS:
            if want[k] != want[k]:  # NaN: denominator 0
                assert g[k] is None, (keys, k)
            else:
                assert abs(g[k] - want[k]) <= 0.01, (keys, k, g[k], want[k])


def test_agent_week_matches_duckdb(run, weekly):
    rows = [r for r in weekly if r["level"] == "agent"]
    ref = run.sql("SELECT * FROM vw_kpi_agent_week")
    ref["week_start"] = ref["week_start"].astype(str)
    _compare(rows, ref, ["employee_id", "week_start"])


def test_team_week_matches_duckdb(run, weekly):
    rows = [r for r in weekly if r["level"] == "team"]
    ref = run.sql("SELECT * FROM vw_kpi_team_week")
    ref["week_start"] = ref["week_start"].astype(str)
    _compare(rows, ref, ["team", "week_start"])
