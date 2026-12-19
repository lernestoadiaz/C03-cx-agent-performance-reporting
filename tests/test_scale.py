"""Scale run (spec §7): 364 days through the same generator and pipeline, in temporary folders (fixture scale_run)."""

from __future__ import annotations

import pandas as pd
import pytest


@pytest.mark.slow
def test_scale_run_364_days(scale_run):
    out, result = scale_run.out, scale_run.result

    ad = pd.read_csv(out / "agent_day.csv", dtype={"date": str, "week_start": str})
    assert len(ad) == result["rows"] > 13_000
    assert not ad.duplicated(["employee_id", "date"]).any()
    assert ad["week_start"].nunique() == 52
    assert result["elapsed"] < 60, f"pipeline took {result['elapsed']} s"
    print(f"\nscale: {len(ad):,} agent-day rows | generate {scale_run.t_generate:.1f} s | "
          f"pipeline {result['elapsed']:.1f} s")
