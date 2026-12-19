"""Sheets vs DuckDB reconciliation (C03-T11, spec §7).

Builds the reference fingerprint of a pipeline run from DuckDB and, when given the fingerprint taken from the
Google Sheet (tests/sheet_fingerprint.js, run in a signed-in browser tab of the sheet), compares both.

Fingerprints (identical recipe on both sides):
- agent-day: rows, distinct employee_id + date, sum of each measure, SHA-256 of the sorted lines
  "date,employee_id,team,skill,<14 measures>" (fct_agent_day vs the sheet tabs data_agent_day and scorecard);
- agent-week and team-week: SHA-256 of the sorted lines "level,week_start,key,<14 measures>"
  (vw_kpi_agent_week + vw_kpi_team_week vs the sheet tab scorecard_week);
- data_quality: SHA-256 of the sorted lines "source<TAB>check_name<TAB>date<TAB>value<TAB>detail".

Measures are integers, so equal hashes mean every row and every sum is identical. Ratios are recomputed as
sum/sum from those measures; the sheet values are checked against them within their display rounding
(browser side). Looker computes its ratios from the same measures (D-C03-15).

Usage (from the case folder):
    python -m src.reconcile                                  # print the DuckDB reference
    python -m src.reconcile --sheet path/to/sheet.json       # compare; exit code 1 if anything differs
    python -m src.reconcile --period scale --sheet ...       # same for the 364-day run
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import duckdb
import pandas as pd

from .pipeline import MEASURES, PROCESSED

DIRS = {"published": PROCESSED, "scale": PROCESSED / "scale"}


def _sha(lines: list[str]) -> str:
    return hashlib.sha256("\n".join(sorted(lines)).encode("utf-8")).hexdigest()


def _js_num(v) -> str:
    """Number as JavaScript's String(Number(x)) prints it, so both sides hash the same text."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    f = float(v)
    return str(int(f)) if f.is_integer() else repr(f)


def _txt(v) -> str:
    return "" if v is None or (isinstance(v, float) and math.isnan(v)) else str(v)


def reference(out_dir: Path) -> dict:
    con = duckdb.connect(str(out_dir / "c03.duckdb"), read_only=True)
    day = con.sql("SELECT * FROM fct_agent_day").df()
    day["date"] = pd.to_datetime(day["date"]).dt.strftime("%Y-%m-%d")
    agent_week = con.sql("SELECT * FROM vw_kpi_agent_week").df()
    team_week = con.sql("SELECT * FROM vw_kpi_team_week").df()
    total = con.sql("SELECT * FROM vw_kpi_total").df().iloc[0]
    con.close()

    def m(r) -> list[str]:
        return [str(int(r[c])) for c in MEASURES]

    week_lines = []
    for level, df, key in (("agent", agent_week, "employee_id"), ("team", team_week, "team")):
        df["week_start"] = pd.to_datetime(df["week_start"]).dt.strftime("%Y-%m-%d")
        week_lines += [",".join([level, r["week_start"], r[key], *m(r)]) for _, r in df.iterrows()]

    dq = pd.read_csv(out_dir / "data_quality.csv", dtype={"date": str, "detail": str}, keep_default_na=False)
    dq_lines = ["\t".join([_txt(r["source"]), _txt(r["check_name"]), _txt(r["date"]),
                           _js_num(r["value"]) if r["value"] != "" else "", _txt(r["detail"])])
                for _, r in dq.iterrows()]
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    return {
        "run_id": manifest["run_id"],
        "agent_day": {
            "rows": len(day),
            "distinct": int(day[["employee_id", "date"]].drop_duplicates().shape[0]),
            "sums": {c: int(day[c].sum()) for c in MEASURES},
            "hash": _sha([",".join([r["date"], r["employee_id"], r["team"], r["skill"], *m(r)])
                          for _, r in day.iterrows()]),
        },
        "scorecard_week": {"rows": len(week_lines), "levels": {"agent": len(agent_week), "team": len(team_week)},
                           "hash": _sha(week_lines)},
        "data_quality": {"rows": len(dq), "hash": _sha(dq_lines)},
        "total_ratios": {k: float(total[k]) for k in ("cph", "aht_sec", "csat_pct", "qa_score", "productive_pct")},
    }


def compare(ref: dict, sheet: dict) -> list[tuple[str, object, object, bool]]:
    """Rows of (check, DuckDB, Sheet, ok)."""
    rows = []

    def add(name, want, got):
        rows.append((name, want, got, want == got))

    add("run_id (manifest tab)", ref["run_id"], sheet["run_id"])
    for tab in ("data_agent_day", "scorecard"):
        s, r = sheet[tab], ref["agent_day"]
        add(f"{tab}: rows", r["rows"], s["rows"])
        add(f"{tab}: distinct employee_id + date", r["distinct"], s["distinct"])
        add(f"{tab}: 14 measure sums", r["sums"], s["sums"])
        add(f"{tab}: row-level hash", r["hash"], s["hash"])
    add("scorecard_week: rows by level", ref["scorecard_week"]["levels"], sheet["scorecard_week"]["levels"])
    add("scorecard_week: row-level hash", ref["scorecard_week"]["hash"], sheet["scorecard_week"]["hash"])
    add("data_quality: rows", ref["data_quality"]["rows"], sheet["data_quality"]["rows"])
    add("data_quality: row-level hash", ref["data_quality"]["hash"], sheet["data_quality"]["hash"])
    for tab in ("scorecard", "scorecard_week"):
        for k, v in sheet[tab]["ratios"].items():
            ok = v["maxExcess"] == 0 and v["nullMismatch"] == 0
            rows.append((f"{tab}: {k} vs sum/sum ({v['checked']} values)", "within display rounding",
                         f"excess {v['maxExcess']}, null mismatches {v['nullMismatch']}", ok))
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--period", choices=sorted(DIRS), default="published")
    parser.add_argument("--sheet", type=Path, help="fingerprint JSON taken from the sheet")
    args = parser.parse_args()

    ref = reference(DIRS[args.period])
    if not args.sheet:
        print(json.dumps(ref, indent=2))
        return
    sheet = json.loads(args.sheet.read_text(encoding="utf-8"))
    results = compare(ref, sheet)
    for name, want, got, ok in results:
        shown = "identical" if ok and name.endswith(("hash", "sums")) else f"{want} | {got}"
        print(f"{'OK  ' if ok else 'FAIL'} {name}: {shown}")
    failed = sum(not ok for *_, ok in results)
    print(f"{len(results) - failed}/{len(results)} checks pass")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
