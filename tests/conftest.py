"""Shared fixtures: one fresh generator + pipeline run of the published period in temporary folders.

The generator keeps the true employee behind every record (never exported), so tests can compare
the pipeline's identity resolution with the ground truth. Independent recomputations use pandas
and zoneinfo, not the SQL in sql/.
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pandas as pd
import pytest

from src import config as C
from src import generate, pipeline

PERIOD = "published"
FAR_FUTURE = date(9999, 12, 31)


def name_norm(text: str) -> str:
    """Independent Python version of the SQL macro name_norm (data_model.md §3)."""
    if "," in text:
        last, first = text.split(",", 1)
        text = f"{first.strip()} {last.strip()}"
    text = "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text.strip()).lower()


def read_source(raw: Path, prefix: str, source: str) -> pd.DataFrame:
    files = sorted((raw / f"{prefix}_synthetic-{source}").glob("*.csv"))
    frames = [pd.read_csv(f, dtype=str, keep_default_na=False, encoding="utf-8-sig").assign(source_file=f.name)
              for f in files]
    return pd.concat(frames, ignore_index=True)


def truth_frames(gen: generate.Generator) -> SimpleNamespace:
    return SimpleNamespace(
        states=pd.DataFrame(gen.rows["states"], columns=["login", "state", "start", "end", "emp"]),
        calls=pd.DataFrame(gen.rows["calls"], columns=["call_id", "login", "direction", "start", "talk", "hold",
                                                       "acw", "disposition", "emp"]),
        tickets=pd.DataFrame(gen.rows["tickets"], columns=["event_id", "ticket_id", "channel", "email", "when",
                                                           "kind", "site", "emp"]),
        csat=pd.DataFrame(gen.rows["csat"], columns=["survey_id", "kind", "contact_id", "name", "when", "score",
                                                     "site", "emp"]),
        qa=pd.DataFrame(gen.rows["qa"], columns=["evaluation_id", "name", "evaluator", "date", "ctype", "cid",
                                                 "score", "crit", "emp"]),
        agent_days=pd.DataFrame(gen.agent_days),
    )


@pytest.fixture(scope="session")
def run(tmp_path_factory):
    raw = tmp_path_factory.mktemp("raw")
    out = tmp_path_factory.mktemp("out")
    gen = generate.build(PERIOD)
    run_file = generate.write(gen, PERIOD, overwrite=True, raw_dir=raw)
    result = pipeline.run(PERIOD, raw_dir=raw, out_dir=out)
    con = duckdb.connect(str(out / "c03.duckdb"), read_only=True)
    con.execute("SET TimeZone = 'UTC'")
    prefix = f"{gen.start:%Y-%m}"
    agents = {a.employee_id: a for a in gen.agents}
    ns = SimpleNamespace(
        gen=gen, raw=raw, out=out, prefix=prefix, run_file=run_file, result=result, con=con,
        agents=agents,
        roster_ids={a.employee_id for a in gen.agents if a.in_roster},
        truth=truth_frames(gen),
        agent_day=pd.read_csv(out / "agent_day.csv", dtype={"date": str, "week_start": str, "month": str}),
        manifest=json.loads((out / "manifest.json").read_text(encoding="utf-8")),
        raw_manifest=json.loads(run_file.read_text(encoding="utf-8")),
        src=lambda source: read_source(raw, prefix, source),
        sql=lambda query: con.sql(query).df(),
        day=gen.day,
    )
    yield ns
    con.close()


@pytest.fixture(scope="session")
def scale_run(tmp_path_factory):
    """One fresh 364-day run in temporary folders, shared by the slow tests (no dependency on local data/)."""
    raw = tmp_path_factory.mktemp("scale_raw")
    out = tmp_path_factory.mktemp("scale_out")
    t = time.perf_counter()
    gen = generate.build("scale")
    generate.write(gen, "scale", overwrite=True, raw_dir=raw)
    t_generate = time.perf_counter() - t
    del gen
    result = pipeline.run("scale", raw_dir=raw, out_dir=out)
    return SimpleNamespace(raw=raw, out=out, result=result, t_generate=t_generate)


@pytest.fixture(scope="session")
def roster(run) -> pd.DataFrame:
    df = run.src("roster")
    df["hire"] = pd.to_datetime(df["hire_date"]).dt.date
    df["term"] = pd.to_datetime(df["termination_date"].replace("", None)).dt.date
    df["term"] = df["term"].where(df["term"].notna(), FAR_FUTURE)
    df["tz"] = df["site"].map(C.SITES)
    return df


def resolve(events: pd.DataFrame, roster: pd.DataFrame, key: str, roster_key: str, ts: str) -> pd.DataFrame:
    """Independent identity resolution: alias match + local date inside the employment range."""
    m = events.merge(roster[[roster_key, "employee_id", "tz", "hire", "term"]],
                     left_on=key, right_on=roster_key, how="inner")
    m["local_date"] = None
    for tz, idx in m.groupby("tz").groups.items():
        m.loc[idx, "local_date"] = m.loc[idx, ts].dt.tz_convert(tz).dt.date
    keep = (m["local_date"] >= m["hire"]) & (m["local_date"] <= m["term"])
    return m[keep]
