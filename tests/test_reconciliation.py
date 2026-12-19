"""Sheets vs DuckDB reconciliation (C03-T11, spec §7): the fingerprint taken from the real Google Sheet
(tests/sheet_fingerprint.js → reports/reconciliation/) must match a fresh pipeline run.

If the pipeline output changes, this fails until the sheet is refreshed and its fingerprint taken again, so the
published report can never silently drift from the engine.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src import reconcile

EVIDENCE = Path(__file__).resolve().parents[1] / "reports" / "reconciliation" / "sheet_fingerprint_published.json"


@pytest.mark.skipif(not EVIDENCE.exists(), reason="no sheet fingerprint taken yet")
def test_sheet_matches_fresh_duckdb_run(run):
    sheet = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    failed = [(name, want, got) for name, want, got, ok in reconcile.compare(reconcile.reference(run.out), sheet) if not ok]
    assert not failed, failed


def test_fingerprint_detects_a_changed_row(run):
    ref = reconcile.reference(run.out)
    tampered = json.loads(json.dumps(ref["agent_day"]))
    tampered["hash"] = "0" * 64
    sheet = {"run_id": ref["run_id"], "data_agent_day": tampered, "scorecard": {**ref["agent_day"], "ratios": {}},
             "scorecard_week": {**ref["scorecard_week"], "ratios": {}}, "data_quality": ref["data_quality"]}
    failed = [name for name, *_, ok in reconcile.compare(ref, sheet) if not ok]
    assert failed == ["data_agent_day: row-level hash"]


SCALE = EVIDENCE.with_name("sheet_fingerprint_scale.json")


@pytest.mark.slow
@pytest.mark.skipif(not SCALE.exists(), reason="no scale fingerprint taken yet")
def test_scale_sheet_matches_scale_duckdb(scale_run):
    """364-day run refreshed in a copy of the report vs a fresh scale run (works in a clean clone)."""
    sheet = json.loads(SCALE.read_text(encoding="utf-8"))
    ref = reconcile.reference(scale_run.out)
    failed = [(name, want, got) for name, want, got, ok in reconcile.compare(ref, sheet) if not ok]
    assert not failed, failed
