"""DuckDB pipeline (C03-T08): raw exports -> staging -> identity -> facts -> KPI views -> published CSV + manifest.

All business logic lives in sql/ (reports/data_model.md). This module only orders the SQL files,
fills in the run parameters and publishes the outputs.

Usage (from the case folder):
    python -m src.pipeline                   # published period -> data/processed/
    python -m src.pipeline --period scale    # scale run -> data/processed/scale/ (not published)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import duckdb

from . import config as C

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "sql"
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"

MEASURES = ["logged_sec", "productive_sec", "calls_handled", "call_handle_sec", "tickets_touched",
            "ticket_replies", "tickets_solved", "contacts", "interactions", "csat_responses",
            "csat_satisfied", "qa_evaluations", "qa_score_sum", "qa_critical_fails"]
KPIS = ["cph", "iph", "ipc", "aht_sec", "csat_pct", "qa_score", "qa_critical_rate", "productive_pct"]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(period: str, raw_dir: Path = RAW, out_dir: Path | None = None) -> dict:
    """Build the database and publish outputs. Defaults: data/raw -> data/processed (scale: data/processed/scale)."""
    spec = C.PERIODS[period]
    prefix = f"{spec['start']:%Y-%m}"
    raw_run = raw_dir / f"{prefix}_synthetic-run.json"
    if not raw_run.exists():
        raise SystemExit(f"Missing {raw_run}: run `python -m src.generate --period {period}` first.")
    raw_meta = json.loads(raw_run.read_text(encoding="utf-8"))

    if out_dir is None:
        out_dir = PROCESSED if period == "published" else PROCESSED / period
    out_dir.mkdir(parents=True, exist_ok=True)
    db_path = out_dir / "c03.duckdb"
    for stale in (db_path, db_path.with_suffix(".duckdb.wal")):
        stale.unlink(missing_ok=True)

    tokens = {
        "${RAW}": (raw_dir / f"{prefix}_synthetic").as_posix(),
        "${SQL_DIR}": SQL_DIR.as_posix(),
        "${START}": raw_meta["start"],
        "${END}": raw_meta["end"],
        "${HELPDESK_TZ}": C.HELPDESK_TZ,
    }
    timings = {}
    t_start = time.perf_counter()
    con = duckdb.connect(str(db_path))
    con.execute("SET TimeZone = 'UTC'")
    for sql_file in sorted(SQL_DIR.glob("[0-9][0-9]_*.sql")):
        sql = sql_file.read_text(encoding="utf-8")
        for token, value in tokens.items():
            sql = sql.replace(token, value)
        t = time.perf_counter()
        con.execute(sql)
        timings[sql_file.stem] = round(time.perf_counter() - t, 2)

    agent_day = out_dir / "agent_day.csv"
    data_quality = out_dir / "data_quality.csv"
    con.execute(f"COPY (SELECT * FROM fct_agent_day ORDER BY date, employee_id) TO '{agent_day.as_posix()}' (HEADER)")
    con.execute(f"COPY (SELECT * FROM dq_summary) TO '{data_quality.as_posix()}' (HEADER)")

    rows = con.execute("SELECT count(*) FROM fct_agent_day").fetchone()[0]
    sums = dict(zip(MEASURES, con.execute(
        "SELECT " + ", ".join(f"CAST(sum({m}) AS BIGINT)" for m in MEASURES) + " FROM fct_agent_day").fetchone()))
    totals = dict(zip(KPIS, con.execute("SELECT " + ", ".join(KPIS) + " FROM vw_kpi_total").fetchone()))
    team_rows = con.execute(
        "SELECT team, " + ", ".join(f"CAST(sum({m}) AS BIGINT)" for m in MEASURES)
        + " FROM fct_agent_day GROUP BY team ORDER BY team").fetchall()
    by_team = {r[0]: dict(zip(MEASURES, r[1:])) for r in team_rows}
    con.close()

    elapsed = round(time.perf_counter() - t_start, 2)
    manifest = {
        "run_id": hashlib.sha256((raw_meta["config_hash"] + sha256(agent_day)).encode()).hexdigest()[:12],
        "period": period, "start": raw_meta["start"], "end": raw_meta["end"], "seed": raw_meta["seed"],
        "generator_config_hash": raw_meta["config_hash"],
        "raw_run_manifest_sha256": sha256(raw_run),
        "files": {"agent_day.csv": {"rows": rows, "sha256": sha256(agent_day)},
                  "data_quality.csv": {"sha256": sha256(data_quality)}},
        "measure_sums": sums,
        "measure_sums_by_team": by_team,
        "kpi_totals": {k: (round(v, 6) if v is not None else None) for k, v in totals.items()},
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"out_dir": out_dir, "rows": rows, "elapsed": elapsed, "timings": timings, "manifest": manifest}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--period", choices=sorted(C.PERIODS), default="published")
    args = parser.parse_args()
    result = run(args.period)
    print(f"agent_day rows: {result['rows']:,} | pipeline time: {result['elapsed']} s")
    print("SQL step times (s):", result["timings"])
    print("KPI totals:", result["manifest"]["kpi_totals"])
    print(f"Outputs: {result['out_dir'].relative_to(ROOT).as_posix()}/ (agent_day.csv, data_quality.csv, manifest.json)")


if __name__ == "__main__":
    main()
