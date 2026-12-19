"""C03-T12 · Analyze: the figures quoted in reports/analysis.md and reports/data_quality.md (reports/analysis/figures.json)
are exactly what src/analysis.py computes from a fresh run, and they recover the planted stories and defects.

The generator's truth is used only to name the planted agents and defects, never to compute a figure.
Skipped when Node.js is not installed (BQ2 runs apps_script/Logic.gs).
"""

from __future__ import annotations

import json
import shutil
from datetime import timedelta

import pytest

from src import analysis
from src import config as C

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")


@pytest.fixture(scope="module")
def fig(run):
    return json.loads(analysis.dumps(analysis.compute(run.out)))


def test_saved_figures_match_a_fresh_run(fig):
    """If the engine or the analysis changes, this fails until `python -m src.analysis` is run and the text reviewed."""
    assert analysis.FIGURES.exists(), "run `python -m src.analysis` first"
    saved = json.loads(analysis.FIGURES.read_text(encoding="utf-8"))
    assert saved == fig


def test_figures_are_sum_over_sum_and_match_the_manifest(run, fig):
    for k in ("cph", "iph", "ipc", "productive_pct"):
        assert fig["bq1"]["total"][k] == pytest.approx(run.manifest["kpi_totals"][k], abs=1e-4), k
    assert fig["bq1"]["p7"]["aht_weighted"] == pytest.approx(run.manifest["kpi_totals"]["aht_sec"], abs=0.01)
    assert fig["bq1"]["p7"]["aht_avg_of_daily"] - fig["bq1"]["p7"]["aht_weighted"] > 5, "P7"


def test_bq1_p3_mover(run, fig):
    movers = [(e, a.transfers[0]) for e, a in run.agents.items() if a.transfers]
    assert [(m["employee_id"], m["from"], m["to"], m["first_day_new_team"]) for m in fig["bq1"]["p3_movers"]] == [
        (e, C.PLANTED["p3_from"], C.PLANTED["p3_to"], str(day)) for e, (day, _team) in movers]


def test_bq2_p1_p2(run, fig):
    b = fig["bq2"]
    assert b["p1"]["gap"] >= 5
    qa_off = b["team_week_status_counts"]["qa_score"]
    assert max(qa_off, key=lambda t: qa_off[t].get("Off target", 0)) == "Delta"
    sups = [s["supervisor"] for s in b["p2_cedar_by_supervisor"]]
    assert sups == [C.SUPERVISORS["Cedar"], C.PLANTED["p2_new_supervisor"]]
    assert b["p2_cedar_by_supervisor"][1]["first_day"] == str(run.day(C.PLANTED["p2_day"]))


def test_bq3_p5_fast_agents_rank_at_the_top(run, fig):
    fast = {e for e, a in run.agents.items() if a.fast}
    top5 = {a["employee_id"] for a in fig["bq3"]["fastest5"]}
    assert len(fast & top5) >= 4
    assert fig["bq3"]["pearson"]["aht_qa_vs_team"] > 0 and fig["bq3"]["pearson"]["aht_csat"] > 0


def test_bq4_cohort_is_the_planted_one(run, fig):
    hire = run.day(C.PLANTED["p4_day"])
    assert fig["bq4"]["cohort_hire_date"] == str(hire)
    assert {m["employee_id"] for m in fig["bq4"]["members"]} == {e for e, a in run.agents.items()
                                                                if a.in_roster and a.hire == hire}
    curve = fig["bq4"]["curve_median"]
    assert curve[0]["cph_rel"] < curve[-1]["cph_rel"] and curve[0]["aht_rel"] > curve[-1]["aht_rel"]


def test_bq4_sensitivity_is_consistent_with_the_main_rule(fig):
    """The 90 % / 110 % row of the sensitivity table is the BQ4 answer; looser thresholds never do worse."""
    b = fig["bq4"]
    rows = {(r["cph_share"], r["aht_share"]): r for r in b["sensitivity"]}
    base = rows[(analysis.BQ4_CPH_SHARE, analysis.BQ4_AHT_SHARE)]
    assert base["hires_reaching_in_period"] == b["reached_in_period"]
    assert base["hires_sustaining_to_end"] == sum(m["reached_through_end_from_week"] is not None for m in b["members"])
    ordered = [rows[k] for k in sorted(rows)]                      # loosest first
    reach = [r["hires_reaching_in_period"] for r in ordered]
    assert reach == sorted(reach, reverse=True)                    # stricter rule: fewer hires get there
    firsts = [r["median_first_week"] for r in ordered]
    seen = [f for f in firsts if f is not None]
    assert seen == sorted(seen) and firsts[: len(seen)] == seen    # a stricter rule is never reached sooner


def test_bq5_defects_are_located(run, fig):
    b, start = fig["bq5"], C.PERIODS["published"]["start"]
    day = lambda n: str(start + timedelta(days=n))
    assert b["x5_duplicate_export"]["day"] == day(C.DEFECTS["x5_day"])
    assert b["x6_missing_ticket_day"]["day"] == day(C.DEFECTS["x6_day"])
    assert b["x6_missing_ticket_day"]["tickets_touched_that_day"] == 0
    assert b["x7_unknown_state"]["seconds"] > 0
    holders = b["x8_reused_login"]["holders"]
    assert len(holders) == 2 and holders[0]["last_day"] < holders[1]["first_day"]
    assert b["x9_contractor"]["calls"] > 0 and b["x9_contractor"]["share_of_interactions"] < 0.01
    assert b["x4_totals_rows"]["aht_if_kept"] > 1.9 * b["x4_totals_rows"]["aht_fixed"]
    for s in ("csat", "qa"):
        m = b["x2_name_matching"][s]
        assert m["unmatched_exact_text"] > 5 * m["unmatched_after_normalization"]
