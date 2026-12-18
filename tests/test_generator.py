"""C03-T07 · Synthetic generator: reproducibility, coherence between sources, export defects,
planted stories and calibration (reports/data_generation.md)."""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from src import config as C
from src import generate

from .conftest import PERIOD, name_norm


# ---------------------------------------------------------------- reproducibility (spec §7)

def test_same_seed_gives_byte_identical_files(run, tmp_path):
    again = generate.write(generate.build(PERIOD), PERIOD, overwrite=True, raw_dir=tmp_path)
    assert json.loads(again.read_text(encoding="utf-8")) == run.raw_manifest


def test_different_seed_gives_different_data(run):
    other = generate.Generator(run.gen.start, run.gen.days, C.MASTER_SEED + 1)
    other.build_agents()
    profile = lambda g: [(a.first, a.last, a.site, a.skill, round(a.speed, 6)) for a in g.agents]
    assert profile(other) != profile(run.gen)


def test_run_manifest_matches_files_on_disk(run):
    for entry in run.raw_manifest["files"]:
        path = run.raw / entry["path"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"], entry["path"]
        assert len(pd.read_csv(path, dtype=str, encoding="utf-8-sig")) == entry["rows"], entry["path"]


def test_file_layout(run):
    days = run.gen.days
    folder = lambda s: sorted(p.name for p in (run.raw / f"{run.prefix}_synthetic-{s}").glob("*.csv"))
    assert folder("roster") == ["roster.csv"] and folder("team-history") == ["team_history.csv"]
    assert len(folder("agent-states")) == days + 1                 # + spill-over UTC date of the last day
    assert len(folder("calls")) == days + 2                        # + spill-over + one re-export (X5)
    assert len(folder("ticket-events")) == days - 1                # one missing day (X6)
    assert len(folder("csat")) == days
    period_months = {f"{run.day(i):%Y-%m}" for i in range(days)}
    assert {n[3:10] for n in folder("qa")} <= period_months


# ---------------------------------------------------------------- coherence between sources

def test_calls_sit_inside_on_call_and_acw_states(run):
    st, calls = run.truth.states, run.truth.calls
    on_call = st[st["state"] == "On Call"].assign(dur=lambda d: (d["end"] - d["start"]).dt.total_seconds())
    acw = st[st["state"] == "After Call Work"].assign(dur=lambda d: (d["end"] - d["start"]).dt.total_seconds())
    m = calls.merge(on_call[["login", "start", "end", "dur"]], on=["login", "start"], how="left", validate="1:1")
    assert m["dur"].notna().all(), "every call starts an On Call state of the same login"
    assert (m["dur"] == m["talk"] + m["hold"]).all()
    m = m.merge(acw[["login", "start", "dur"]].rename(columns={"start": "end", "dur": "acw_dur"}),
                on=["login", "end"], how="left")
    assert (m["acw_dur"] == m["acw"]).all(), "ACW follows the call with the exported duration"


def test_states_never_overlap_per_login(run):
    st = run.truth.states.sort_values(["login", "start"])
    prev_end = st.groupby("login")["end"].shift()
    assert (prev_end.isna() | (st["start"] >= prev_end)).all()


def test_states_only_within_employment(run):
    st = run.truth.states.drop_duplicates(["emp", "start"])
    for emp, g in st.groupby("emp"):
        agent = run.agents[emp]
        local_days = g["start"].dt.tz_convert(ZoneInfo(C.SITES[agent.site])).dt.date
        assert local_days.min() >= agent.hire
        assert agent.term is None or local_days.max() <= agent.term


def test_ticket_work_sits_inside_digital_states(run):
    login_of = {e: a.login for e, a in run.agents.items()}
    digital = run.truth.states[run.truth.states["state"] == "Digital"].sort_values("start")
    ev = run.truth.tickets[run.truth.tickets["kind"].isin(["assigned", "public_reply"])].copy()
    ev["login"] = ev["emp"].map(login_of)
    m = pd.merge_asof(ev.sort_values("when"), digital[["login", "start", "end"]], left_on="when",
                      right_on="start", by="login", direction="backward")
    assert m["start"].notna().all() and (m["when"] <= m["end"]).all()


def test_csat_points_to_existing_completed_contacts(run):
    calls, tickets, csat = run.truth.calls, run.truth.tickets, run.truth.csat
    by_id = calls.set_index("call_id")
    call_end = by_id["start"] + pd.to_timedelta(by_id[["talk", "hold", "acw"]].sum(axis=1), unit="s")
    c = csat[csat["kind"] == "call"]
    assert c["contact_id"].isin(call_end.index).all()
    assert (c["when"].reset_index(drop=True) >= call_end.loc[c["contact_id"]].reset_index(drop=True)).all()

    solved = tickets[tickets["kind"] == "solved"].groupby("ticket_id")["when"].min()
    t = csat[csat["kind"] == "ticket"]
    pre_period = t["contact_id"] < "T1000000"
    assert pre_period.sum() == C.PRE_PERIOD_SURVEYS
    known = t[~pre_period]
    assert known["contact_id"].isin(solved.index).all()
    assert (known["when"].reset_index(drop=True) >= solved.loc[known["contact_id"]].reset_index(drop=True)).all()


def test_qa_evaluates_a_recent_contact_of_the_same_agent(run):
    for row in run.truth.qa.itertuples():
        touches = [d for d, _, cid in run.agents[row.emp].contacts if cid == row.cid]   # a ticket can span days
        assert touches, row.evaluation_id
        assert any(timedelta(0) < row.date - d <= timedelta(days=C.QA_LOOKBACK_DAYS) for d in touches)


def test_roster_and_team_history_integrity(run, roster):
    assert roster["employee_id"].is_unique and roster["agent_email"].is_unique
    dup = roster[roster["phone_login"].duplicated(keep=False)].sort_values("hire")
    assert len(dup) == 2, "only the X8 pair shares a phone login"
    assert dup.iloc[0]["term"] < dup.iloc[1]["hire"], "reused login ranges do not overlap"

    hist = run.src("team-history")
    hist["valid_from"] = pd.to_datetime(hist["valid_from"]).dt.date
    hist["valid_to"] = pd.to_datetime(hist["valid_to"].replace("", None)).dt.date
    for emp, g in hist.sort_values("valid_from").groupby("employee_id"):
        assert g.iloc[0]["valid_from"] == run.agents[emp].hire
        for prev, nxt in zip(g.iloc[:-1].itertuples(), g.iloc[1:].itertuples()):
            assert nxt.valid_from == prev.valid_to + timedelta(days=1), f"{emp}: gap or overlap"
    assert set(hist["employee_id"]) == set(roster["employee_id"])


# ---------------------------------------------------------------- export defects (X1-X10)

def test_x4_totals_row_equals_the_body(run):
    for source, label_col, label, cols in [("agent-states", "State", "Total", ["Duration"]),
                                           ("calls", "call_id", "TOTAL", ["talk_sec", "hold_sec", "acw_sec"])]:
        for path in (run.raw / f"{run.prefix}_synthetic-{source}").glob("*.csv"):
            df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
            body, total = df.iloc[:-1], df.iloc[-1]
            assert total[label_col] == label and (body[label_col] != label).all()
            for col in cols:
                if col == "Duration":
                    secs = body[col].str.split(":", expand=True).astype(int) @ [3600, 60, 1]
                    assert generate.hms(int(secs.sum())) == total[col]
                else:
                    assert body[col].astype(int).sum() == int(total[col])


def test_x5_reexport_duplicates_one_day(run):
    folder = run.raw / f"{run.prefix}_synthetic-calls"
    day = run.day(C.DEFECTS["x5_day"])
    assert (folder / f"calls_{day}_reexport.csv").read_bytes() == (folder / f"calls_{day}.csv").read_bytes()
    assert len(list(folder.glob("*_reexport.csv"))) == 1


def test_x6_one_ticket_day_missing(run):
    names = {p.name for p in (run.raw / f"{run.prefix}_synthetic-ticket-events").glob("*.csv")}
    expected = {f"ticket_events_{run.day(i)}.csv" for i in range(run.gen.days)}
    assert expected - names == {f"ticket_events_{run.day(C.DEFECTS['x6_day'])}.csv"}


def test_x7_new_state_code_from_day_50(run):
    st = run.src("agent-states")
    coaching = st[st["State"] == "Coaching"]
    assert len(coaching) > 0
    first_utc = pd.to_datetime(coaching["Start Time (UTC)"]).min().date()
    assert first_utc >= run.day(C.DEFECTS["x7_day"])
    catalog = pd.read_csv(generate.ROOT / "sql" / "ref_state_catalog.csv", dtype=str)
    assert "Coaching" not in set(catalog["state"]), "X7 must stay visible as an unknown code"


def test_x8_reused_login_used_by_both_employees(run):
    reused = run.truth.calls.groupby("login")["emp"].nunique()
    logins = set(reused[reused > 1].index)
    assert len(logins) == 1
    assert run.truth.calls[run.truth.calls["login"].isin(logins)]["emp"].nunique() == 2


def test_x9_contractor_in_platforms_not_in_roster(run, roster):
    assert "ext.contractor01" not in set(roster["phone_login"])
    assert (run.src("calls")["agent_login"] == "ext.contractor01").any()
    assert (run.src("agent-states")["Agent Login"] == "ext.contractor01").any()
    assert run.src("ticket-events")["agent_email"].str.startswith("contractor01@").any()


def test_x2_x3_x10_formats(run):
    calls_file = next((run.raw / f"{run.prefix}_synthetic-calls").glob("*.csv"))
    states_file = next((run.raw / f"{run.prefix}_synthetic-agent-states").glob("*.csv"))
    assert calls_file.read_bytes()[:3] == b"\xef\xbb\xbf" and states_file.read_bytes()[:3] != b"\xef\xbb\xbf"
    assert run.src("ticket-events")["event_time"].str.match(r".*T\d\d:\d\d:\d\d[+-]\d\d:\d\d$").all()
    assert run.src("csat")["Responded At"].str.match(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$").all()
    names = run.src("csat")["Agent Name"]
    assert names.str.contains(",").mean() > 0.05 and (names == names.str.upper()).any()


# ---------------------------------------------------------------- planted stories (ground truth)

def test_planted_stories_exist_in_the_generator(run):
    agents = [a for a in run.gen.agents if a.in_roster]
    qa = run.truth.qa.assign(team=lambda d: [run.agents[e].team_on(x) for e, x in zip(d["emp"], d["date"])])
    delta = qa[qa["team"] == "Delta"]["score"].mean()
    rest = qa[qa["team"] != "Delta"]["score"].mean()
    assert rest - delta >= 5, "P1"

    hist = run.src("team-history")
    p2 = run.day(C.PLANTED["p2_day"])
    cedar = hist[hist["team"] == "Cedar"]
    old = cedar[cedar["supervisor"] == C.SUPERVISORS["Cedar"]]
    new = cedar[cedar["supervisor"] == C.PLANTED["p2_new_supervisor"]]
    assert (old["valid_to"] != "").all() and (pd.to_datetime(old["valid_to"]).dt.date < p2).all(), "P2 old"
    assert len(new) > 0 and (pd.to_datetime(new["valid_from"]).dt.date >= p2).all(), "P2 new"

    movers = [a for a in agents if a.transfers]
    assert [(m.transfers[0][0], m.team, m.transfers[0][1]) for m in movers] == [
        (run.day(C.PLANTED["p3_day"]), "Boreal", "Ember")], "P3"

    assert sum(a.hire == run.day(C.PLANTED["p4_day"]) for a in agents) == C.PLANTED["p4_size"], "P4"

    fast = [a for a in agents if a.fast]
    assert len(fast) == C.PLANTED["p5_size"] and all(a.skill != "digital" for a in fast), "P5"
    calls = run.truth.calls.assign(handle=lambda d: d["talk"] + d["hold"] + d["acw"],
                                   fast=lambda d: d["emp"].map(lambda e: run.agents[e].fast))
    aht = calls.groupby("fast")["handle"].mean()
    assert aht[True] <= 0.85 * aht[False], "P5 handle time"


# ---------------------------------------------------------------- calibration (data_generation.md §4)

def test_calibration_within_design_bands(run):
    ad = run.truth.agent_days
    ad = ad[ad["in_roster"] & ~ad["new_hire"]]
    cph = (ad.assign(c=ad["calls"] + ad["tickets"]).groupby("skill")
           .apply(lambda g: g["c"].sum() / (g["productive_sec"].sum() / 3600), include_groups=False))
    assert 5.3 <= cph["voice"] <= 6.4 and 6.3 <= cph["blended"] <= 7.6 and 7.2 <= cph["digital"] <= 8.7
    aht = ad["handle_sec"].sum() / ad["calls"].sum()
    assert 420 <= aht <= 510
    scores = run.truth.csat["score"]
    assert 0.80 <= (scores >= 4).mean() <= 0.90
    assert 79 <= run.truth.qa["score"].mean() <= 86
    assert 7.0 <= (ad["productive_sec"] / 3600).mean() <= 7.8
