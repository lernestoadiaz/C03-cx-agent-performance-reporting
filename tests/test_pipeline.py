"""C03-T08 · DuckDB pipeline: grain, identity against the generator's ground truth, independent
recomputation from the raw exports (pandas + zoneinfo), attribution rules, data quality, KPI
aggregation and the published manifest (reports/kpi_catalog.md, reports/data_model.md)."""

from __future__ import annotations

import hashlib
import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from src import config as C
from src import generate, pipeline

from .conftest import PERIOD, name_norm, resolve

MEASURES = pipeline.MEASURES
PRODUCTIVE = {"Available", "On Call", "After Call Work", "Digital"}


def as_str_dates(df: pd.DataFrame, col: str = "local_date") -> pd.DataFrame:
    return df.assign(**{col: df[col].astype(str)})


# ---------------------------------------------------------------- published artefacts and reproducibility

def test_pipeline_is_reproducible(run, tmp_path):
    again = pipeline.run(PERIOD, raw_dir=run.raw, out_dir=tmp_path)
    assert again["manifest"] == run.manifest


def test_local_outputs_match_a_fresh_run(run):
    """The files in data/raw and data/processed are exactly what the code produces from scratch."""
    local_raw = generate.RAW / f"{run.prefix}_synthetic-run.json"
    local_out = pipeline.PROCESSED / "manifest.json"
    if not (local_raw.exists() and local_out.exists()):
        pytest.skip("no local run in data/; run `python -m src.run` first")
    assert json.loads(local_raw.read_text(encoding="utf-8")) == run.raw_manifest
    assert json.loads(local_out.read_text(encoding="utf-8")) == run.manifest


def test_manifest_matches_published_files(run):
    ad, m = run.agent_day, run.manifest
    assert m["files"]["agent_day.csv"]["rows"] == len(ad)
    for name in ("agent_day.csv", "data_quality.csv"):
        assert hashlib.sha256((run.out / name).read_bytes()).hexdigest() == m["files"][name]["sha256"]
    assert {k: int(v) for k, v in ad[MEASURES].sum().items()} == m["measure_sums"]
    by_team = {t: {k: int(v) for k, v in g[MEASURES].sum().items()} for t, g in ad.groupby("team")}
    assert by_team == m["measure_sums_by_team"]
    assert (m["start"], m["end"]) == (str(run.gen.start), str(run.gen.end))


# ---------------------------------------------------------------- grain (spec §7)

def test_one_row_per_agent_day_with_complete_attributes(run):
    ad = run.agent_day
    assert not ad.duplicated(["employee_id", "date"]).any()
    assert ad[["employee_id", "agent_name", "site", "team", "supervisor", "skill"]].notna().all().all()
    assert set(ad["employee_id"]) <= run.roster_ids
    assert ad["date"].between(str(run.gen.start), str(run.gen.end)).all()
    activity = ad[["logged_sec", "contacts", "ticket_replies", "tickets_solved", "csat_responses", "qa_evaluations"]]
    assert (activity.sum(axis=1) > 0).all(), "no empty rows"
    assert (pd.to_datetime(ad["week_start"]).dt.day_of_week == 0).all() and ad["week_start"].nunique() == 13


def test_measure_identities(run):
    ad = run.agent_day
    assert (ad[MEASURES] >= 0).all().all()
    assert (ad["contacts"] == ad["calls_handled"] + ad["tickets_touched"]).all()
    assert (ad["interactions"] == ad["calls_handled"] + ad["ticket_replies"]).all()
    assert (ad["productive_sec"] <= ad["logged_sec"]).all()
    assert (ad["tickets_touched"] <= ad["ticket_replies"]).all()
    assert (ad["csat_satisfied"] <= ad["csat_responses"]).all()
    assert (ad["qa_score_sum"] <= 100 * ad["qa_evaluations"]).all()
    assert (ad["qa_critical_fails"] <= ad["qa_evaluations"]).all()


# ---------------------------------------------------------------- identity vs ground truth (X1, X8, X9)

def _expected(emp: pd.Series, roster_ids: set) -> pd.Series:
    return emp.where(emp.isin(roster_ids)).fillna("-")


def test_calls_and_ticket_events_resolve_to_the_true_agent(run):
    ic = run.sql("SELECT call_id, employee_id FROM int_calls")
    m = ic.merge(run.truth.calls[["call_id", "emp"]], on="call_id", how="inner", validate="1:1")
    assert len(m) == len(ic) == len(run.truth.calls)
    assert (m["employee_id"].fillna("-") == _expected(m["emp"], run.roster_ids)).all()

    it = run.sql("SELECT event_id, employee_id FROM int_ticket_events")
    m = it.merge(run.truth.tickets[["event_id", "emp"]], on="event_id", how="inner", validate="1:1")
    assert len(m) == len(it)
    assert (m["employee_id"].fillna("-") == _expected(m["emp"], run.roster_ids)).all()


def test_states_resolve_to_the_true_agent(run):
    s = run.sql("SELECT phone_login, state, CAST(epoch(start_utc) AS BIGINT) AS start_s, employee_id FROM int_states")
    t = run.truth.states.assign(start_s=lambda d: d["start"].map(lambda x: int(x.timestamp())))
    m = s.merge(t[["login", "state", "start_s", "emp"]], left_on=["phone_login", "state", "start_s"],
                right_on=["login", "state", "start_s"], how="inner", validate="1:1")
    assert len(m) == len(s)
    assert (m["employee_id"].fillna("-") == _expected(m["emp"], run.roster_ids)).all()


def test_reused_login_is_split_by_validity(run):
    calls = run.sql("SELECT phone_login, employee_id, local_date FROM int_calls WHERE employee_id IS NOT NULL")
    reused = calls.groupby("phone_login")["employee_id"].nunique()
    login = reused[reused > 1].index
    assert len(login) == 1
    for emp, g in calls[calls["phone_login"] == login[0]].groupby("employee_id"):
        agent = run.agents[emp]
        g = g.assign(local_date=pd.to_datetime(g["local_date"]).dt.date)
        assert g["local_date"].min() >= agent.hire and (agent.term is None or g["local_date"].max() <= agent.term)


def test_no_activity_of_unresolved_identities_reaches_the_facts(run):
    resolved_calls = run.sql(f"""SELECT count(*) AS n FROM int_calls WHERE employee_id IS NOT NULL
                                 AND local_date BETWEEN DATE '{run.gen.start}' AND DATE '{run.gen.end}'""")["n"][0]
    assert run.agent_day["calls_handled"].sum() == resolved_calls
    contractor = run.sql("SELECT count(*) AS n FROM int_calls WHERE phone_login = 'ext.contractor01'")["n"][0]
    assert contractor > 0
    assert run.sql("SELECT count(*) AS n FROM int_calls WHERE phone_login = 'ext.contractor01' "
                   "AND employee_id IS NOT NULL")["n"][0] == 0


# ---------------------------------------------------------------- independent recomputation from raw exports

def _compare(recomputed: pd.DataFrame, ad: pd.DataFrame, cols: dict[str, str]) -> None:
    rec = as_str_dates(recomputed).rename(columns={"local_date": "date"})
    rec = rec[rec["date"].between(str(ad["date"].min()), str(ad["date"].max()))]
    m = rec.merge(ad, on=["employee_id", "date"], how="left", validate="1:1", indicator=True)
    assert (m["_merge"] == "both").all(), "every recomputed agent-day exists in the fact table"
    for rec_col, fact_col in cols.items():
        assert (m[rec_col] == m[fact_col]).all(), fact_col
    # and fact rows with activity in this source are all recomputed
    for fact_col in cols.values():
        assert (ad[fact_col] > 0).sum() == (m[fact_col] > 0).sum(), fact_col


def test_states_recomputed_from_raw(run, roster):
    st = run.src("agent-states")
    st = st[st["Agent Login"] != ""].drop_duplicates(["Agent Login", "Start Time (UTC)", "State"])
    st["start"] = pd.to_datetime(st["Start Time (UTC)"]).dt.tz_localize("UTC")
    st["sec"] = st["Duration"].str.split(":", expand=True).astype(int) @ [3600, 60, 1]
    r = resolve(st, roster, "Agent Login", "phone_login", "start")
    r = r.assign(logged=np.where(r["State"] != "Offline", r["sec"], 0),
                 productive=np.where(r["State"].isin(PRODUCTIVE), r["sec"], 0))
    agg = r.groupby(["employee_id", "local_date"], as_index=False)[["logged", "productive"]].sum()
    _compare(agg, run.agent_day, {"logged": "logged_sec", "productive": "productive_sec"})


def test_calls_recomputed_from_raw(run, roster):
    calls = run.src("calls")
    calls = calls[calls["call_id"] != "TOTAL"].drop_duplicates("call_id")       # files read in name order
    calls["start"] = pd.to_datetime(calls["start_utc"], utc=True)
    calls["handle"] = calls[["talk_sec", "hold_sec", "acw_sec"]].astype(int).sum(axis=1)
    r = resolve(calls[calls["talk_sec"].astype(int) > 0], roster, "agent_login", "phone_login", "start")
    agg = r.groupby(["employee_id", "local_date"], as_index=False).agg(n=("call_id", "size"), h=("handle", "sum"))
    _compare(agg, run.agent_day, {"n": "calls_handled", "h": "call_handle_sec"})


def test_tickets_recomputed_from_raw(run, roster):
    ev = run.src("ticket-events").drop_duplicates("event_id")
    ev["when"] = pd.to_datetime(ev["event_time"], utc=True, format="ISO8601")
    r = resolve(ev, roster, "agent_email", "agent_email", "when")
    r = r.assign(reply=r["event_type"] == "public_reply", solved=r["event_type"] == "solved",
                 touched=np.where(r["event_type"] == "public_reply", r["ticket_id"], None))
    agg = r.groupby(["employee_id", "local_date"], as_index=False).agg(
        replies=("reply", "sum"), solved=("solved", "sum"), touched=("touched", "nunique"))
    agg = agg[agg["replies"] + agg["solved"] > 0]
    _compare(agg, run.agent_day, {"replies": "ticket_replies", "solved": "tickets_solved", "touched": "tickets_touched"})


def test_facts_match_the_generator_day_by_day(run):
    gd = run.truth.agent_days
    gd = gd[gd["in_roster"]].assign(date=lambda d: d["date"].astype(str))
    m = gd.merge(run.agent_day, on=["employee_id", "date"], how="left", validate="1:1", suffixes=("_g", ""))
    assert m["logged_sec"].notna().all(), "every worked day is in the fact table"
    assert (run.agent_day["logged_sec"] > 0).sum() == len(gd)
    assert (m["productive_sec_g"] == m["productive_sec"]).all()
    assert (m["calls"] == m["calls_handled"]).all() and (m["handle_sec"] == m["call_handle_sec"]).all()
    x6 = str(run.day(C.DEFECTS["x6_day"]))
    ok = m["date"] != x6
    assert (m.loc[ok, "replies"] == m.loc[ok, "ticket_replies"]).all()
    assert (m.loc[ok, "tickets"] == m.loc[ok, "tickets_touched"]).all()
    assert (m.loc[~ok, "ticket_replies"] == 0).all() and m.loc[~ok, "replies"].sum() > 0, "X6 day is a visible gap"


# ---------------------------------------------------------------- attribution rules (kpi_catalog.md §1)

def test_csat_attribution_rules(run):
    ic = run.sql("SELECT survey_id, contact_id, employee_id, attribution, name_matches, local_date, "
                 "responded_local FROM int_csat")
    m = ic.merge(run.truth.csat[["survey_id", "name", "emp"]], on="survey_id", how="inner", validate="1:1")
    assert len(m) == len(ic) == run.src("csat")["Survey ID"].nunique()
    m["contractor"] = ~m["emp"].isin(run.roster_ids)
    m["typo"] = [name_norm(n) != name_norm(run.agents[e].display) for n, e in zip(m["name"], m["emp"])]
    resolved = m["employee_id"].notna()

    assert (m.loc[resolved, "employee_id"] == m.loc[resolved, "emp"]).all(), "never attributed to the wrong agent"
    assert (~resolved <= (m["contractor"] | m["typo"])).all(), "unresolved only for contractor or typo"
    assert (m["contractor"] <= ~resolved).all()
    pre = m["contact_id"].str.match(r"^T0\d{6}$")             # tickets solved before the period
    assert pre.sum() == C.PRE_PERIOD_SURVEYS
    assert set(m.loc[pre & ~m["typo"], "attribution"]) == {"name_fallback"}, "F4 fallback"
    assert set(m.loc[~pre & ~m["contractor"] & ~m["typo"], "attribution"]) <= {"contact", "name_fallback"}
    contact = m["attribution"] == "contact"
    assert ((m.loc[contact, "name_matches"] == False) == m.loc[contact, "typo"]).all()   # noqa: E712
    assert (pd.to_datetime(m["responded_local"]).dt.normalize() == pd.to_datetime(m["local_date"])).all(), \
        "dated on the response"


def test_qa_unresolved_rows_are_exactly_the_typos(run):
    iq = run.sql("SELECT evaluation_id, employee_id FROM int_qa")
    m = iq.merge(run.truth.qa[["evaluation_id", "name", "emp"]], on="evaluation_id", validate="1:1")
    typo = pd.Series([name_norm(n) != name_norm(run.agents[e].display) for n, e in zip(m["name"], m["emp"])])
    assert typo.sum() > 0
    assert (m["employee_id"].isna() == typo).all()
    assert (m.loc[~typo, "employee_id"] == m.loc[~typo, "emp"]).all()


def test_team_and_supervisor_follow_history_by_date(run):
    hist = run.src("team-history").assign(valid_from=lambda d: pd.to_datetime(d["valid_from"]))
    ad = run.agent_day.assign(d=pd.to_datetime(run.agent_day["date"])).sort_values("d")
    m = pd.merge_asof(ad, hist.sort_values("valid_from"), left_on="d", right_on="valid_from",
                      by="employee_id", suffixes=("", "_h"))
    assert (m["team"] == m["team_h"]).all() and (m["supervisor"] == m["supervisor_h"]).all()

    mover = ad[ad["employee_id"].isin({e for e, a in run.agents.items() if a.transfers})]
    p3 = str(run.day(C.PLANTED["p3_day"]))
    assert set(mover.loc[mover["date"] < p3, "team"]) == {"Boreal"}
    assert set(mover.loc[mover["date"] >= p3, "team"]) == {"Ember"}
    cedar = ad[ad["team"] == "Cedar"]
    p2 = str(run.day(C.PLANTED["p2_day"]))
    assert set(cedar.loc[cedar["date"] < p2, "supervisor"]) == {C.SUPERVISORS["Cedar"]}
    assert set(cedar.loc[cedar["date"] >= p2, "supervisor"]) == {C.PLANTED["p2_new_supervisor"]}


def test_rows_after_termination_keep_the_last_team(run):
    ad = run.agent_day
    late = ad[[run.agents[e].term is not None and d > str(run.agents[e].term)
               for e, d in zip(ad["employee_id"], ad["date"])]]
    assert len(late) > 0
    assert (late[["logged_sec", "contacts", "qa_evaluations"]].sum(axis=1) == 0).all(), "only late CSAT"
    for row in late.itertuples():
        agent = run.agents[row.employee_id]
        assert row.team == agent.team_on(agent.term)


# ---------------------------------------------------------------- data quality summary (BQ5)

def test_data_quality_summary(run):
    dq = pd.read_csv(run.out / "data_quality.csv", dtype={"date": str, "detail": str})
    get = lambda source, check: dq[(dq["source"] == source) & (dq["check_name"] == check)]
    n_files = lambda s: len(list((run.raw / f"{run.prefix}_synthetic-{s}").glob("*.csv")))

    assert get("agent-states", "totals_rows_dropped")["value"].item() == n_files("agent-states")     # X4
    assert get("calls", "totals_rows_dropped")["value"].item() == n_files("calls")

    dup = get("calls", "duplicate_rows_removed")                                                       # X5
    reexport = next((run.raw / f"{run.prefix}_synthetic-calls").glob("*_reexport.csv"))
    assert len(dup) == 1 and dup["detail"].item() == reexport.name
    assert dup["value"].item() == len(pd.read_csv(reexport, encoding="utf-8-sig")) - 1
    assert dq[dq["check_name"] == "duplicate_rows_removed"]["source"].tolist() == ["calls"]

    gaps = dq[dq["check_name"] == "coverage_gap"]                                                      # X6
    assert gaps[["source", "date"]].values.tolist() == [["ticket-events", str(run.day(C.DEFECTS["x6_day"]))]]

    unknown = dq[dq["check_name"] == "unknown_state_seconds"]                                          # X7
    st = run.src("agent-states")
    coaching = st[st["State"] == "Coaching"]["Duration"].str.split(":", expand=True).astype(int) @ [3600, 60, 1]
    assert unknown["detail"].tolist() == ["state=Coaching"] and unknown["value"].item() == coaching.sum()

    for source in ("agent-states", "calls", "ticket-events"):                                          # X9
        details = set(get(source, "unresolved_rows")["detail"])
        assert details and all("contractor01" in d for d in details), source

    fallback = run.sql("SELECT count(*) AS n FROM int_csat WHERE attribution = 'name_fallback'")["n"][0]
    assert get("csat", "csat_name_fallback")["value"].sum() == fallback
    share = dq[dq["check_name"] == "resolved_share"].set_index("source")["value"]
    assert set(share.index) == {"agent-states", "calls", "ticket-events", "csat", "qa"} and (share > 0.95).all()


# ---------------------------------------------------------------- KPI views (sum / sum)

def _kpis(g: pd.DataFrame) -> pd.DataFrame:
    div = lambda n, d: n / d.where(d != 0)
    return pd.DataFrame({
        "cph": div(g["contacts"], g["productive_sec"] / 3600), "iph": div(g["interactions"], g["productive_sec"] / 3600),
        "ipc": div(g["interactions"], g["contacts"]), "aht_sec": div(g["call_handle_sec"], g["calls_handled"]),
        "csat_pct": div(g["csat_satisfied"], g["csat_responses"]), "qa_score": div(g["qa_score_sum"], g["qa_evaluations"]),
        "qa_critical_rate": div(g["qa_critical_fails"], g["qa_evaluations"]),
        "productive_pct": div(g["productive_sec"], g["logged_sec"])})


@pytest.mark.parametrize("view, keys", [("vw_kpi_team_week", ["team", "week_start"]),
                                        ("vw_kpi_agent_week", ["employee_id", "week_start"]),
                                        ("vw_kpi_team_month", ["team", "month"])])
def test_kpi_views_are_sum_over_sum(run, view, keys):
    expected = _kpis(run.agent_day.groupby(keys)[MEASURES].sum())
    got = run.sql(f"SELECT * FROM {view}").assign(
        **({"week_start": lambda d: d["week_start"].astype(str)} if "week_start" in keys else {}))
    got = got.set_index(keys)[expected.columns].loc[expected.index]
    pd.testing.assert_frame_equal(got.astype(float), expected.astype(float), check_exact=False, rtol=1e-12)


def test_total_kpis_match_manifest_and_differ_from_average_of_ratios(run):
    total = _kpis(run.agent_day[MEASURES].sum().to_frame().T).iloc[0]
    for k, v in run.manifest["kpi_totals"].items():
        assert v == pytest.approx(total[k], abs=1e-6), k
    daily = _kpis(run.agent_day[MEASURES])["aht_sec"].mean()
    assert abs(daily - total["aht_sec"]) > 1, "P7: average of daily AHT is not the weighted AHT"


# ---------------------------------------------------------------- planted stories recovered from the published table

def _ratio(df: pd.DataFrame, num: str, den: str) -> float:
    return df[num].sum() / df[den].sum()


def test_planted_stories_recovered_from_published_table(run):
    """P1, P4 and P5 seen from agent_day.csv alone (what Sheets, Looker and the analysis read), with the BQ3/BQ4
    rules of spec §1.1. The generator's truth is used only to name the planted agents, never to measure them."""
    ad = run.agent_day

    # P1 (BQ2): team Delta's QA is clearly below the rest
    delta, rest = ad[ad["team"] == "Delta"], ad[ad["team"] != "Delta"]
    assert _ratio(rest, "qa_score_sum", "qa_evaluations") - _ratio(delta, "qa_score_sum", "qa_evaluations") >= 5, "P1"

    # P5 (BQ3): voice agents with >= 200 calls and >= 4 evaluations; fast agents are faster and score lower
    g = ad.groupby("employee_id")[MEASURES].sum()
    g = g[(g["calls_handled"] >= 200) & (g["qa_evaluations"] >= 4)]
    fast = {e for e, a in run.agents.items() if a.fast}
    assert fast <= set(g.index), "P5: every fast agent is in the BQ3 population"
    f, r = g[g.index.isin(fast)], g[~g.index.isin(fast)]
    assert _ratio(f, "call_handle_sec", "calls_handled") <= 0.85 * _ratio(r, "call_handle_sec", "calls_handled"), "P5 AHT"
    assert _ratio(f, "qa_score_sum", "qa_evaluations") < _ratio(r, "qa_score_sum", "qa_evaluations"), "P5 QA"
    assert _ratio(f, "csat_satisfied", "csat_responses") < _ratio(r, "csat_satisfied", "csat_responses"), "P5 CSAT"
    per_agent = pd.DataFrame({"aht": g["call_handle_sec"] / g["calls_handled"],
                              "qa": g["qa_score_sum"] / g["qa_evaluations"]})
    assert per_agent["aht"].corr(per_agent["qa"]) > 0, "P5: lower AHT goes with lower QA"

    # P4 (BQ4): the cohort ramps up toward its peers: median CPH and sum/sum AHT of the other agents of the same
    # team and skill in the same ISO week (CPH is not comparable across channels, D-C03-10, D-C03-17)
    hire = run.day(C.PLANTED["p4_day"])
    cohort = {e for e, a in run.agents.items() if a.in_roster and a.hire == hire}
    assert len(cohort) == C.PLANTED["p4_size"]
    peers = ["team", "skill", "week_start"]
    w = ad.groupby(["employee_id", *peers])[MEASURES].sum().reset_index()
    w = w[w["productive_sec"] > 0]
    w["cph"] = w["contacts"] / (w["productive_sec"] / 3600)
    w["aht"] = w["call_handle_sec"] / w["calls_handled"]
    vet = w[~w["employee_id"].isin(cohort)]
    team_cph = vet.groupby(peers)["cph"].median().rename("team_cph")
    team_aht = vet.groupby(peers)[["call_handle_sec", "calls_handled"]].sum()
    team_aht = (team_aht["call_handle_sec"] / team_aht["calls_handled"]).rename("team_aht")
    c = w[w["employee_id"].isin(cohort)].join(team_cph, on=peers).join(team_aht, on=peers)
    assert c["team_cph"].notna().all() and c["team_aht"].notna().all(), "P4: every cohort week has peers"
    c["cph_rel"], c["aht_rel"] = c["cph"] / c["team_cph"], c["aht"] / c["team_aht"]
    first_week, last_week = c["week_start"].min(), c["week_start"].max()
    start, end = c[c["week_start"] == first_week], c[c["week_start"] == last_week]
    assert start["cph_rel"].median() < 0.8 and start["aht_rel"].median() > 1.25, "P4: slow start"
    assert end["cph_rel"].median() > start["cph_rel"].median() + 0.1, "P4: CPH catches up"
    assert end["aht_rel"].median() < start["aht_rel"].median() - 0.2, "P4: AHT converges"
    reached = c[(c["cph_rel"] >= 0.9) & (c["aht_rel"] <= 1.1)]["employee_id"].nunique()
    assert reached >= 1, "P4: at least one new hire reaches the BQ4 threshold within the period"
