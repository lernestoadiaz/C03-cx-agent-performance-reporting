"""Analyze (C03-T12): every figure quoted in reports/analysis.md and reports/data_quality.md, from one pipeline run.

Inputs: the published run (agent_day.csv and the DuckDB database in data/processed/) and the targets tab of the
sheet (reports/analysis/targets.csv). BQ2 statuses and streaks come from apps_script/Logic.gs run in Node, the
same code as the sheet, never from a Python copy. KPIs are SUM(numerator) / SUM(denominator) (kpi_catalog.md §4).

Usage (from the case folder):
    python -m src.analysis            # writes reports/analysis/figures.json
    python -m src.analysis --check    # compares a fresh computation with the saved figures (no write)
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from . import config as C
from .pipeline import MEASURES, PROCESSED, ROOT

ANALYSIS_DIR = ROOT / "reports" / "analysis"
TARGETS = ANALYSIS_DIR / "targets.csv"
FIGURES = ANALYSIS_DIR / "figures.json"
EXPORT_WEEKLY = ROOT / "tests" / "apps_script" / "export_weekly.mjs"

BQ3_MIN_CALLS, BQ3_MIN_EVALS = 200, 4          # spec §1.1 BQ3
BQ4_CPH_SHARE, BQ4_AHT_SHARE = 0.90, 1.10      # spec §1.1 BQ4 (D-C03-17)
BQ4_SENSITIVITY = [(0.80, 1.20), (0.85, 1.15), (0.90, 1.10), (0.95, 1.05), (1.00, 1.00)]   # thresholds are a policy choice
TARGET_KPIS = ["cph", "aht_sec", "csat_pct", "qa_score"]
STATUSES = ["On target", "Near", "Off target", "No data", "No target"]


# ---------------------------------------------------------------- helpers

def kpis(df: pd.DataFrame) -> pd.DataFrame:
    """KPI columns from summed measures (same formulas as the kpis() macro in sql/06_kpi_views.sql)."""
    div = lambda a, b: a / b.where(b != 0)
    return pd.DataFrame({
        "cph": div(df["contacts"], df["productive_sec"] / 3600),
        "iph": div(df["interactions"], df["productive_sec"] / 3600),
        "ipc": div(df["interactions"], df["contacts"]),
        "aht_sec": div(df["call_handle_sec"], df["calls_handled"]),
        "csat_pct": div(df["csat_satisfied"], df["csat_responses"]),
        "qa_score": div(df["qa_score_sum"], df["qa_evaluations"]),
        "qa_critical_rate": div(df["qa_critical_fails"], df["qa_evaluations"]),
        "productive_pct": div(df["productive_sec"], df["logged_sec"]),
    }, index=df.index)


def group_kpis(ad: pd.DataFrame, keys) -> pd.DataFrame:
    return kpis(ad.groupby(keys)[MEASURES].sum())


def total_kpis(ad: pd.DataFrame) -> pd.Series:
    return kpis(ad[MEASURES].sum().to_frame().T).iloc[0]


def r(x, nd: int = 4):
    """JSON-friendly rounding; NaN -> None."""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return None
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (int,)):
        return x
    return round(float(x), nd)


def spearman(a: pd.Series, b: pd.Series) -> float:
    """Spearman rank correlation = Pearson on average ranks (no scipy dependency)."""
    return a.rank().corr(b.rank())


def frame_records(df: pd.DataFrame, nd: int = 4) -> list[dict]:
    return [{k: (r(v, nd) if isinstance(v, (float, np.floating, np.integer)) else v) for k, v in row.items()}
            for row in df.to_dict("records")]


def weekly_statuses(out_dir: Path, targets: Path = TARGETS) -> pd.DataFrame:
    node = shutil.which("node")
    if node is None:
        raise SystemExit("Node.js is required for BQ2 (runs apps_script/Logic.gs).")
    out = subprocess.run([node, str(EXPORT_WEEKLY), str(out_dir), str(targets)], capture_output=True, text=True,
                         encoding="utf-8", check=True)
    w = pd.DataFrame(json.loads(out.stdout))
    w["week_start"] = w["week_start"].astype(str)
    return w


# ---------------------------------------------------------------- BQ1 · productivity by agent, team and ISO week

def bq1(ad: pd.DataFrame, con) -> dict:
    weeks = sorted(ad["week_start"].unique())
    tw = group_kpis(ad, ["team", "week_start"]).reset_index()
    start = ad["date"].min()
    hired = set(con.sql(f"SELECT employee_id FROM dim_employee WHERE hire_date > DATE '{start}'").df()["employee_id"])
    first4, last4 = weeks[:4], weeks[-4:]
    team = []
    for t, g in ad.groupby("team"):
        k = total_kpis(g)
        a, b = total_kpis(g[g["week_start"].isin(first4)]), total_kpis(g[g["week_start"].isin(last4)])
        gs = g[~g["employee_id"].isin(hired)]
        sa, sb = total_kpis(gs[gs["week_start"].isin(first4)]), total_kpis(gs[gs["week_start"].isin(last4)])
        cph_w = tw[tw["team"] == t]["cph"]
        team.append({"team": t, "skill_mix": g.drop_duplicates("employee_id")["skill"].value_counts().to_dict(),
                     "cph": r(k["cph"]), "iph": r(k["iph"]), "ipc": r(k["ipc"]), "productive_pct": r(k["productive_pct"]),
                     "cph_first4": r(a["cph"]), "cph_last4": r(b["cph"]),
                     "cph_first4_without_hires": r(sa["cph"]), "cph_last4_without_hires": r(sb["cph"]),
                     "cph_week_min": r(cph_w.min()), "cph_week_max": r(cph_w.max())})
    skill = group_kpis(ad, "skill")[["cph", "iph", "ipc", "productive_pct"]].reset_index()
    team_skill = group_kpis(ad, ["team", "skill"])["cph"].unstack()

    # Spread of agent CPH over the period within each skill (agents with >= 40 productive hours)
    ag = ad.groupby(["employee_id", "skill"])[MEASURES].sum()
    ag = ag[ag["productive_sec"] >= 40 * 3600]
    ag_k = kpis(ag).reset_index()
    spread = ag_k.groupby("skill")["cph"].describe(percentiles=[0.1, 0.5, 0.9])[["count", "10%", "50%", "90%"]]
    spread = spread.reset_index().rename(columns={"10%": "p10", "50%": "p50", "90%": "p90", "count": "agents"})

    company = group_kpis(ad, "week_start")[["cph", "iph", "productive_pct"]].reset_index()
    # Same series without the agents hired during the period and without days missing a daily export
    gaps = set(con.sql("SELECT date::VARCHAR AS d FROM dq_summary WHERE check_name = 'coverage_gap'").df()["d"])
    steady = ad[~ad["employee_id"].isin(hired) & ~ad["date"].isin(gaps)]
    company = company.merge(group_kpis(steady, "week_start")[["cph", "productive_pct"]]
                            .rename(columns={"cph": "cph_steady", "productive_pct": "productive_pct_steady"}).reset_index(),
                            on="week_start")

    # P3: one agent moves from Boreal to Ember (team attribution by date)
    mover_days = ad.groupby("employee_id")["team"].nunique()
    movers = []
    for e in mover_days[mover_days > 1].index:
        g = ad[ad["employee_id"] == e].sort_values("date")
        first_new = g[g["team"] != g["team"].iloc[0]]["date"].min()
        movers.append({"employee_id": e, "agent_name": g["agent_name"].iloc[0], "from": g["team"].iloc[0],
                       "to": g["team"].iloc[-1], "first_day_new_team": first_new,
                       "days_from": int((g["date"] < first_new).sum()), "days_to": int((g["date"] >= first_new).sum()),
                       "cph_before": r(total_kpis(g[g["date"] < first_new])["cph"]),
                       "cph_after": r(total_kpis(g[g["date"] >= first_new])["cph"])})

    # P7: weighted AHT vs average of daily AHT
    day = kpis(ad.set_index(["employee_id", "date"])[MEASURES])
    weighted = total_kpis(ad)["aht_sec"]
    avg_daily = day["aht_sec"].mean()
    per_agent = []
    for e, g in ad[ad["calls_handled"] > 0].groupby("employee_id"):
        w_ = g["call_handle_sec"].sum() / g["calls_handled"].sum()
        a_ = (g["call_handle_sec"] / g["calls_handled"]).mean()
        per_agent.append({"employee_id": e, "skill": g["skill"].iloc[0], "weighted": w_, "avg_daily": a_,
                          "gap": a_ - w_})
    pa = pd.DataFrame(per_agent).sort_values("gap", key=abs, ascending=False)
    team_week = kpis(ad.groupby(["team", "week_start"])[MEASURES].sum())["cph"]
    avg_of_agent_cph = ad.groupby(["team", "week_start", "employee_id"])[MEASURES].sum()
    avg_of_agent_cph = kpis(avg_of_agent_cph)["cph"].groupby(["team", "week_start"]).mean()
    p7_cph_gap = (avg_of_agent_cph - team_week).abs()
    return {
        "weeks": len(weeks), "first_week": weeks[0], "last_week": weeks[-1],
        "total": {k: r(v) for k, v in total_kpis(ad)[["cph", "iph", "ipc", "productive_pct"]].items()},
        "by_team": team, "by_skill": frame_records(skill),
        "cph_by_team_and_skill": {t: {s: r(v) for s, v in row.items() if not np.isnan(v)} for t, row in team_skill.iterrows()}, "agent_cph_spread_by_skill": frame_records(spread, 2),
        "company_by_week": frame_records(company),
        "steady_excludes": {"hired_in_period": sorted(hired), "coverage_gap_days": sorted(gaps)},
        "p3_movers": movers,
        "p7": {"aht_weighted": r(weighted, 2), "aht_avg_of_daily": r(avg_daily, 2),
               "agents_with_gap_over_10s": int((pa["gap"].abs() > 10).sum()), "agents_with_calls": len(pa),
               "largest_gaps": frame_records(pa.head(3), 2),
               "team_week_cph_max_gap_avg_of_agents": r(p7_cph_gap.max(), 3)},
    }


# ---------------------------------------------------------------- BQ2 · targets, traffic lights and streaks

def bq2(ad: pd.DataFrame, weekly: pd.DataFrame) -> dict:
    team_w = weekly[weekly["level"] == "team"]
    agent_w = weekly[weekly["level"] == "agent"]
    team_status = {}
    for k in TARGET_KPIS:
        counts = team_w.groupby("team")[f"{k}_status"].value_counts().unstack(fill_value=0)
        team_status[k] = {t: {s: int(row.get(s, 0)) for s in STATUSES if row.get(s, 0)} for t, row in counts.iterrows()}
    last = weekly["week_start"].max()
    team_last = {t: {k: g[f"{k}_status"].iloc[0] for k in TARGET_KPIS}
                 for t, g in team_w[team_w["week_start"] == last].groupby("team")}
    team_max_off = {t: {k: int(pd.to_numeric(g[f"{k}_weeks_off"], errors="coerce").max() or 0) for k in TARGET_KPIS}
                    for t, g in team_w.groupby("team")}

    agents = {}
    for k in TARGET_KPIS:
        off = pd.to_numeric(agent_w[f"{k}_weeks_off"], errors="coerce")
        on = pd.to_numeric(agent_w[f"{k}_weeks_on"], errors="coerce")
        best_off = agent_w.assign(off=off).groupby("employee_id")["off"].max()
        best_on = agent_w.assign(on=on).groupby("employee_id")["on"].max()
        names = agent_w.drop_duplicates("employee_id", keep="last").set_index("employee_id")[["agent_name", "team", "skill"]]
        top = best_off.sort_values(ascending=False).head(5)
        cur = agent_w[agent_w["week_start"] == last].assign(off=off)
        agents[k] = {
            "agents_with_data": int(best_off.notna().sum()),
            "agents_off_2plus_consecutive": int((best_off >= 2).sum()),
            "agents_on_8plus_consecutive": int((best_on >= 8).sum()),
            "agents_off_in_last_week_streak_2plus": int((cur["off"] >= 2).sum()),
            "longest_off": [{"employee_id": e, **names.loc[e].to_dict(), "weeks": int(v)} for e, v in top.items() if v > 0],
        }

    # Whole period by team (team rules: team -> general) — period target = target in force on the last day
    period = group_kpis(ad, "team")[TARGET_KPIS].reset_index()

    # CSAT: lowest agents (>= 100 responses) and each team's CSAT without its three lowest agents
    ag = ad.groupby(["employee_id", "agent_name", "team"])[MEASURES].sum()
    ag = ag[ag["csat_responses"] >= 100]
    ag_csat = kpis(ag)["csat_pct"].sort_values()
    lowest_csat = [{"employee_id": e, "agent_name": n, "team": t, "csat_pct": r(v), "responses": int(ag.loc[(e, n, t), "csat_responses"])}
                   for (e, n, t), v in ag_csat.head(5).items()]
    team_csat_wo3 = {}
    for t, g in ad.groupby("team"):
        low3 = ag_csat[ag_csat.index.get_level_values("team") == t].head(3).index.get_level_values(0)
        team_csat_wo3[t] = {"csat_pct": r(total_kpis(g)["csat_pct"]),
                            "without_lowest3": r(total_kpis(g[~g["employee_id"].isin(low3)])["csat_pct"]),
                            "lowest3": list(low3)}

    # P1: QA by team
    qa_team = group_kpis(ad, "team")[["qa_score", "qa_critical_rate"]].reset_index()
    delta = total_kpis(ad[ad["team"] == "Delta"])["qa_score"]
    rest = total_kpis(ad[ad["team"] != "Delta"])["qa_score"]

    # P2: Cedar by supervisor (history by date)
    cedar = ad[ad["team"] == "Cedar"]
    by_sup = cedar.groupby("supervisor").agg(first=("date", "min"), last=("date", "max"))
    sup_k = group_kpis(cedar, "supervisor")[TARGET_KPIS]
    p2 = [{"supervisor": s, "first_day": by_sup.loc[s, "first"], "last_day": by_sup.loc[s, "last"],
           **{k: r(sup_k.loc[s, k]) for k in TARGET_KPIS}} for s in by_sup.sort_values("first").index]
    return {
        "targets_file": "reports/analysis/targets.csv", "last_week": last,
        "team_week_status_counts": team_status, "team_status_last_week": team_last,
        "team_max_consecutive_off": team_max_off, "agents": agents,
        "team_period_kpis": frame_records(period),
        "lowest_csat_agents": lowest_csat, "team_csat_without_lowest3": team_csat_wo3,
        "p1": {"delta_qa": r(delta, 2), "rest_qa": r(rest, 2), "gap": r(rest - delta, 2),
               "qa_by_team": frame_records(qa_team)},
        "p2_cedar_by_supervisor": p2,
    }


# ---------------------------------------------------------------- BQ3 · speed vs quality

def bq3(ad: pd.DataFrame) -> dict:
    g = ad.groupby(["employee_id", "agent_name", "team", "skill"])[MEASURES].sum()
    pop = g[(g["calls_handled"] >= BQ3_MIN_CALLS) & (g["qa_evaluations"] >= BQ3_MIN_EVALS)]
    k = kpis(pop)[["aht_sec", "qa_score", "csat_pct"]].reset_index()
    k["aht_quartile"] = pd.qcut(k["aht_sec"], 4, labels=["Q1 fastest", "Q2", "Q3", "Q4 slowest"])
    pop_q = pop.reset_index().merge(k[["employee_id", "aht_quartile"]], on="employee_id")
    quart = kpis(pop_q.groupby("aht_quartile", observed=True)[MEASURES].sum())[["aht_sec", "qa_score", "csat_pct"]]
    quart["agents"] = pop_q.groupby("aht_quartile", observed=True)["employee_id"].nunique()
    # QA relative to the agent's team (P1 puts Delta ~8 points lower): evaluation-weighted difference
    team_qa = kpis(ad.groupby("team")[MEASURES].sum())["qa_score"]
    pop_q["qa_expected"] = pop_q["qa_evaluations"] * pop_q["team"].map(team_qa)
    qsum = pop_q.groupby("aht_quartile", observed=True)[["qa_score_sum", "qa_expected", "qa_evaluations"]].sum()
    quart["qa_vs_team"] = (qsum["qa_score_sum"] - qsum["qa_expected"]) / qsum["qa_evaluations"]
    k["qa_vs_team"] = k["qa_score"] - k["team"].map(team_qa)
    fastest = k.sort_values("aht_sec").head(5)
    rest = k.sort_values("aht_sec").iloc[5:]
    f5 = kpis(pop.loc[pop.index.get_level_values(0).isin(fastest["employee_id"])].sum().to_frame().T).iloc[0]
    r5 = kpis(pop.loc[pop.index.get_level_values(0).isin(rest["employee_id"])].sum().to_frame().T).iloc[0]
    return {
        "population": {"agents": len(k), "min_calls": BQ3_MIN_CALLS, "min_evaluations": BQ3_MIN_EVALS,
                       "qa_evaluations_per_agent": [int(pop["qa_evaluations"].min()), r(pop["qa_evaluations"].mean(), 1),
                                                    int(pop["qa_evaluations"].max())],
                       "skills": k["skill"].value_counts().to_dict()},
        "pearson": {"aht_qa": r(k["aht_sec"].corr(k["qa_score"]), 3), "aht_csat": r(k["aht_sec"].corr(k["csat_pct"]), 3),
                    "aht_qa_vs_team": r(k["aht_sec"].corr(k["qa_vs_team"]), 3)},
        "spearman": {"aht_qa": r(spearman(k["aht_sec"], k["qa_score"]), 3),
                     "aht_csat": r(spearman(k["aht_sec"], k["csat_pct"]), 3),
                     "aht_qa_vs_team": r(spearman(k["aht_sec"], k["qa_vs_team"]), 3)},
        "by_aht_quartile": frame_records(quart.reset_index().assign(aht_quartile=lambda d: d["aht_quartile"].astype(str))),
        "fastest5": frame_records(fastest.drop(columns="aht_quartile")),
        "fastest5_vs_rest": {"aht": [r(f5["aht_sec"], 1), r(r5["aht_sec"], 1)], "qa": [r(f5["qa_score"], 2), r(r5["qa_score"], 2)],
                             "csat": [r(f5["csat_pct"]), r(r5["csat_pct"])]},
    }


# ---------------------------------------------------------------- BQ4 · new hire ramp (peers = same team and skill)

def ramp_outcome(c: pd.DataFrame, cph_share: float, aht_share: float) -> dict:
    """Result of the BQ4 rule for one pair of thresholds: the median new hire and each hire."""
    cur = c.groupby("tenure_week")[["cph_rel", "aht_rel"]].median()
    ok = (cur["cph_rel"] >= cph_share) & (cur["aht_rel"] <= aht_share)
    weeks = list(ok.index)
    first = next((w for w in weeks if ok[w]), None)
    sustained_median = next((w for w in weeks if ok.loc[w:].all()), None)
    reached = sustained = 0
    for _, g in c.sort_values("tenure_week").groupby("employee_id"):
        hit = g[(g["cph_rel"] >= cph_share) & (g["aht_rel"] <= aht_share)]["tenure_week"].tolist()
        wk = g["tenure_week"].tolist()
        reached += bool(hit)
        sustained += any(all(x in hit for x in wk if h <= x) for h in hit)
    return {"cph_share": cph_share, "aht_share": aht_share, "median_first_week": first,
            "median_sustained_from_week": sustained_median, "hires": int(c["employee_id"].nunique()),
            "hires_reaching_in_period": int(reached), "hires_sustaining_to_end": int(sustained)}


def bq4(ad: pd.DataFrame, con) -> dict:
    emp = con.sql("SELECT employee_id, hire_date::VARCHAR AS hire_date FROM dim_employee").df()
    start = ad["date"].min()
    hires = emp[emp["hire_date"] > start].groupby("hire_date")["employee_id"].apply(sorted)
    cohort_date = max(hires.index, key=lambda d: len(hires[d]))     # the planted cohort: the largest hire batch
    cohort = set(hires[cohort_date])
    peers = ["team", "skill", "week_start"]
    w = ad.groupby(["employee_id", *peers])[MEASURES].sum().reset_index()
    w = w[w["productive_sec"] > 0]
    w["cph"] = w["contacts"] / (w["productive_sec"] / 3600)
    w["aht"] = w["call_handle_sec"] / w["calls_handled"].where(w["calls_handled"] > 0)
    vet = w[~w["employee_id"].isin(cohort)]
    ref = pd.concat([vet.groupby(peers)["cph"].median().rename("peer_cph"),
                     vet.groupby(peers)["employee_id"].nunique().rename("peers"),
                     (vet.groupby(peers)["call_handle_sec"].sum() / vet.groupby(peers)["calls_handled"].sum()).rename("peer_aht")],
                    axis=1)
    c = w[w["employee_id"].isin(cohort)].join(ref, on=peers)
    c["tenure_week"] = (pd.to_datetime(c["week_start"]) - pd.Timestamp(cohort_date)).dt.days // 7 + 1
    c["cph_rel"], c["aht_rel"] = c["cph"] / c["peer_cph"], c["aht"] / c["peer_aht"]
    c["reached"] = (c["cph_rel"] >= BQ4_CPH_SHARE) & (c["aht_rel"] <= BQ4_AHT_SHARE)
    members = []
    for e, g in c.sort_values("tenure_week").groupby("employee_id"):
        hit = g[g["reached"]]["tenure_week"].tolist()
        weeks = g["tenure_week"].tolist()
        sustained = next((wk for wk in hit if all(x in hit for x in weeks if wk <= x)), None)
        lastw = g.iloc[-1]
        members.append({"employee_id": e, "agent_name": ad.loc[ad["employee_id"] == e, "agent_name"].iloc[0],
                        "team": g["team"].iloc[0], "skill": g["skill"].iloc[0],
                        "peers_min": int(g["peers"].min()), "peers_max": int(g["peers"].max()),
                        "first_week_reached": hit[0] if hit else None, "weeks_reached": len(hit),
                        "reached_through_end_from_week": sustained,
                        "last_week": int(lastw["tenure_week"]), "last_cph_rel": r(lastw["cph_rel"], 3),
                        "last_aht_rel": r(lastw["aht_rel"], 3)})
    curve = c.groupby("tenure_week")[["cph_rel", "aht_rel"]].median().reset_index()
    return {"cohort_hire_date": cohort_date, "cohort_size": len(cohort), "rule": {"cph_share": BQ4_CPH_SHARE,
            "aht_share": BQ4_AHT_SHARE, "peers": "same team and skill, same ISO week, cohort excluded"},
            "members": members, "curve_median": frame_records(curve, 3),
            "reached_in_period": sum(m["first_week_reached"] is not None for m in members),
            "sensitivity": [ramp_outcome(c, cs, a) for cs, a in BQ4_SENSITIVITY]}


# ---------------------------------------------------------------- BQ5 · KPIs with and without the data fixes

def bq5(ad: pd.DataFrame, con, dq: pd.DataFrame) -> dict:
    q = lambda sql: con.sql(sql).df()
    one = lambda sql: con.sql(sql).fetchall()[0]
    tot = total_kpis(ad)
    m = ad[MEASURES].sum()
    out = {}

    # Identity coverage: interactions (calls + public replies) without a resolved agent
    calls_unres, calls_all = one("SELECT count(*) FILTER (WHERE employee_id IS NULL), count(*) FROM int_calls WHERE talk_sec > 0")
    rep_unres, rep_all = one("SELECT count(*) FILTER (WHERE employee_id IS NULL), count(*) FROM int_ticket_events "
                             "WHERE event_type = 'public_reply'")
    out["interactions_without_identity"] = {"calls": int(calls_unres), "replies": int(rep_unres),
                                            "share": r((calls_unres + rep_unres) / (calls_all + rep_all), 5),
                                            "all_interactions": int(calls_all + rep_all)}
    res = dq[dq["check_name"] == "resolved_share"].set_index("source")["value"].to_dict()
    out["resolved_share_by_source"] = {k: r(v, 5) for k, v in res.items()}

    # X4 totals rows kept (calls): AHT if the TOTAL row of each file were read as a call
    n_tot, s_tot = one("SELECT count(*), sum(talk_sec + hold_sec + acw_sec) FROM stg_calls WHERE is_total")
    aht_x4 = (m["call_handle_sec"] + s_tot) / (m["calls_handled"] + n_tot)
    # X4 totals rows kept (states): Productive Time % if the 'Total' rows were logged time
    st_n, st_s = one("SELECT count(*), sum(duration_sec) FROM stg_agent_states WHERE is_total")
    prod_x4 = m["productive_sec"] / (m["logged_sec"] + st_s)
    out["x4_totals_rows"] = {"calls_rows": int(n_tot), "state_rows": int(st_n),
                             "aht_fixed": r(tot["aht_sec"], 1), "aht_if_kept": r(aht_x4, 1),
                             "productive_pct_fixed": r(tot["productive_pct"]), "productive_pct_if_kept": r(prod_x4)}

    # X5 duplicated export: calls of one day counted twice
    dup = q("""SELECT s.source_file, count(*) AS n, sum(s.talk_sec + s.hold_sec + s.acw_sec) AS sec
               FROM stg_calls s WHERE NOT s.is_total AND s.source_file LIKE '%reexport%' GROUP BY 1""")
    x5_day = str(C.PERIODS["published"]["start"] + pd.Timedelta(days=C.DEFECTS["x5_day"]).to_pytimedelta())
    d = ad[ad["date"] == x5_day]
    dm = d[MEASURES].sum()
    dup_n, dup_s = int(dup["n"].sum()), float(dup["sec"].sum())
    out["x5_duplicate_export"] = {
        "file": dup["source_file"].iloc[0], "day": x5_day, "rows": dup_n,
        "day_calls_fixed": int(dm["calls_handled"]), "day_calls_if_kept": int(dm["calls_handled"] + dup_n),
        "day_cph_fixed": r(dm["contacts"] / (dm["productive_sec"] / 3600), 3),
        "day_cph_if_kept": r((dm["contacts"] + dup_n) / (dm["productive_sec"] / 3600), 3),
        "period_cph_fixed": r(tot["cph"], 4),
        "period_cph_if_kept": r((m["contacts"] + dup_n) / (m["productive_sec"] / 3600), 4)}

    # X6 missing ticket-events file: digital work of that day has productive time but no tickets
    gap = dq[(dq["check_name"] == "coverage_gap")]
    gap_day = gap["date"].iloc[0]
    wk = ad.loc[ad["date"] == gap_day, "week_start"].iloc[0]
    dig = ad[ad["skill"].isin(["digital", "blended"])]
    day_g = dig[dig["date"] == gap_day][MEASURES].sum()
    same_wd = dig[pd.to_datetime(dig["date"]).dt.day_of_week == pd.Timestamp(gap_day).day_of_week]
    same_wd = same_wd[same_wd["date"] != gap_day]
    wk_rows = dig[dig["week_start"] == wk]
    out["x6_missing_ticket_day"] = {
        "day": gap_day, "weekday": pd.Timestamp(gap_day).day_name(), "week_start": wk,
        "digital_blended_agents_that_day": int(dig[dig["date"] == gap_day]["employee_id"].nunique()),
        "tickets_touched_that_day": int(day_g["tickets_touched"]),
        "cph_that_day": r(day_g["contacts"] / (day_g["productive_sec"] / 3600), 3),
        "cph_same_weekday_other_weeks": r(total_kpis(same_wd)["cph"], 3),
        "week_cph_with_gap_day": r(total_kpis(wk_rows)["cph"], 3),
        "week_cph_without_gap_day": r(total_kpis(wk_rows[wk_rows["date"] != gap_day])["cph"], 3),
        "csat_name_fallbacks_next_days": int(dq[(dq["check_name"] == "csat_name_fallback")
                                               & (dq["date"].isin([gap_day, str(pd.Timestamp(gap_day).date() + pd.Timedelta(days=1))]))]["value"].sum())}

    # X7 unknown state code: Coaching counted as logged, non-productive
    unk = float(dq[dq["check_name"] == "unknown_state_seconds"]["value"].sum())
    out["x7_unknown_state"] = {"state": "Coaching", "seconds": int(unk), "productive_pct_fixed": r(tot["productive_pct"], 5),
                               "productive_pct_if_dropped": r(m["productive_sec"] / (m["logged_sec"] - unk), 5),
                               "productive_pct_if_productive": r((m["productive_sec"] + unk) / m["logged_sec"], 5)}

    # X8 reused phone login: resolution without validity dates would give the new hire's work to the leaver
    reused = q("""SELECT phone_login, employee_id, min(local_date)::VARCHAR AS first_day, max(local_date)::VARCHAR AS last_day,
                         count(*) AS calls FROM int_calls
                  WHERE phone_login IN (SELECT phone_login FROM int_calls WHERE employee_id IS NOT NULL
                                        GROUP BY 1 HAVING count(DISTINCT employee_id) > 1)
                  GROUP BY 1, 2 ORDER BY first_day""")
    newer = reused.iloc[-1]
    nh = ad[ad["employee_id"] == newer["employee_id"]]
    out["x8_reused_login"] = {"login": newer["phone_login"], "holders": frame_records(reused),
                              "calls_misattributed_without_validity": int(newer["calls"]),
                              "new_hire_cph_fixed": r(total_kpis(nh)["cph"], 3),
                              "new_hire_aht_fixed": r(total_kpis(nh)["aht_sec"], 1),
                              "new_hire_rows_lost_without_validity": int(len(nh))}

    # X9 contractor not in the roster: excluded from agent KPIs
    con_calls, con_sec = one("SELECT count(*), sum(talk_sec + hold_sec + acw_sec) FROM int_calls "
                             "WHERE employee_id IS NULL AND talk_sec > 0")
    con_rep = int(rep_unres)
    out["x9_contractor"] = {"calls": int(con_calls), "replies": con_rep,
                            "share_of_interactions": r((con_calls + con_rep) / (calls_all + rep_all), 5),
                            "aht_fixed": r(tot["aht_sec"], 2),
                            "aht_if_included": r((m["call_handle_sec"] + con_sec) / (m["calls_handled"] + con_calls), 2)}

    # X2 hand-typed names: QA evaluations whose agent name has a typo stay unresolved (never guessed)
    qa_u, qa_all, qa_u_sum = one("SELECT count(*) FILTER (WHERE employee_id IS NULL), count(*), "
                                 "sum(score) FILTER (WHERE employee_id IS NULL) FROM int_qa")
    out["x2_qa_typos"] = {"evaluations": int(qa_u), "share": r(qa_u / qa_all, 4), "qa_fixed": r(tot["qa_score"], 3),
                          "qa_if_included": r((m["qa_score_sum"] + qa_u_sum) / (m["qa_evaluations"] + qa_u), 3)}

    # CSAT attribution: by contact (rule) vs by the typed agent name (what a manual report would do)
    cs = q("SELECT attribution, coalesce(name_matches, false) AS name_matches, count(*) AS n FROM int_csat GROUP BY ALL ORDER BY ALL")
    by_name = q("""SELECT c.survey_id, c.employee_id AS by_contact, c.satisfied, e.employee_id AS by_name
                   FROM int_csat c
                   LEFT JOIN dim_employee e ON e.name_norm = name_norm(c.agent_name)""")
    moved = by_name[by_name["by_contact"].notna() & by_name["by_name"].notna() & (by_name["by_name"] != by_name["by_contact"])]
    lost = by_name[by_name["by_name"].isna()]
    agent_csat_fixed = by_name.dropna(subset=["by_contact"]).groupby("by_contact")["satisfied"].mean()
    agent_csat_name = by_name.dropna(subset=["by_name"]).groupby("by_name")["satisfied"].mean()
    diff = (agent_csat_name - agent_csat_fixed).abs().dropna()
    out["csat_attribution"] = {"by_rule": {f"{a}{'' if a != 'contact' else ('_name_ok' if nm else '_name_mismatch')}": int(n)
                                           for a, nm, n in cs.itertuples(index=False)},
                               "responses_to_other_agent_by_name": int(len(moved)),
                               "responses_unmatched_by_name": int(len(lost)),
                               "agents_csat_change_over_1pt_by_name": int((diff > 0.01).sum()),
                               "max_agent_csat_change_by_name": r(diff.max(), 4)}
    # X2 without name normalization: exact text match of the typed name with the roster display name
    exact = {src: one(f"SELECT count(*) FILTER (WHERE e.employee_id IS NULL), count(*) FROM {tbl} c "
                      f"LEFT JOIN dim_employee e ON e.display_name = c.{col}")
             for src, tbl, col in [("csat", "int_csat", "agent_name"), ("qa", "int_qa", "evaluated_agent")]}
    norm = {"csat": one("SELECT count(*) FILTER (WHERE e.employee_id IS NULL) FROM int_csat c "
                        "LEFT JOIN dim_employee e ON e.name_norm = name_norm(c.agent_name)")[0],
            "qa": int(qa_u)}
    out["x2_name_matching"] = {s: {"rows": int(exact[s][1]), "unmatched_exact_text": int(exact[s][0]),
                                   "unmatched_after_normalization": int(norm[s]),
                                   "share_exact": r(exact[s][0] / exact[s][1], 4),
                                   "share_normalized": r(norm[s] / exact[s][1], 4)} for s in exact}
    return out


# ---------------------------------------------------------------- data quality summary (data_quality.md)

def quality(con, dq: pd.DataFrame, manifest: dict) -> dict:
    one = lambda sql: con.sql(sql).fetchall()[0]
    raw_rows = {s: int(one(f"SELECT count(*) FROM stg_{s}")[0])
                for s in ["roster", "team_history", "agent_states", "calls", "ticket_events", "csat", "qa"]}
    int_rows = {s: int(one(f"SELECT count(*) FROM int_{s}")[0]) for s in ["states", "calls", "ticket_events", "csat", "qa"]}
    per_check = dq.groupby(["source", "check_name"])["value"].agg(["sum", "count"]).reset_index()
    unresolved_detail = (dq[dq["check_name"] == "unresolved_rows"].groupby(["source", "detail"])["value"].sum()
                         .reset_index().rename(columns={"value": "rows"}))
    aliases = one("SELECT count(*) FROM ref_alias_overrides")[0]
    return {"run_id": manifest["run_id"], "period": [manifest["start"], manifest["end"]],
            "agent_day_rows": manifest["files"]["agent_day.csv"]["rows"],
            "employees": int(one("SELECT count(*) FROM dim_employee")[0]),
            "aliases": int(one("SELECT count(*) FROM dim_alias")[0]), "alias_overrides": int(aliases),
            "staging_rows": raw_rows, "clean_rows": int_rows,
            "checks": frame_records(per_check.rename(columns={"sum": "value", "count": "entries"})),
            "unresolved_by_identifier": frame_records(unresolved_detail)}


# ---------------------------------------------------------------- entry points

def compute(out_dir: Path = PROCESSED, targets: Path = TARGETS) -> dict:
    ad = pd.read_csv(out_dir / "agent_day.csv", dtype={"date": str, "week_start": str, "month": str})
    dq = pd.read_csv(out_dir / "data_quality.csv", dtype={"date": str, "detail": str})
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    con = duckdb.connect(str(out_dir / "c03.duckdb"), read_only=True)
    try:
        con.execute("SET TimeZone = 'UTC'")
        weekly = weekly_statuses(out_dir, targets)
        return {"run_id": manifest["run_id"], "seed": manifest["seed"], "period": [manifest["start"], manifest["end"]],
                "rule": "KPIs are SUM(numerator) / SUM(denominator) over agent-day rows (kpi_catalog.md §4)",
                "bq1": bq1(ad, con), "bq2": bq2(ad, weekly), "bq3": bq3(ad), "bq4": bq4(ad, con),
                "bq5": bq5(ad, con, dq), "data_quality": quality(con, dq, manifest)}
    finally:
        con.close()


def dumps(figures: dict) -> str:
    return json.dumps(figures, indent=1, ensure_ascii=False, default=str) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="compare with reports/analysis/figures.json; write nothing")
    args = parser.parse_args()
    text = dumps(compute())
    if args.check:
        same = FIGURES.exists() and FIGURES.read_text(encoding="utf-8") == text
        print("figures.json is up to date" if same else "figures.json differs from a fresh computation")
        sys.exit(0 if same else 1)
    ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES.write_text(text, encoding="utf-8")
    print(f"Wrote {FIGURES.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
