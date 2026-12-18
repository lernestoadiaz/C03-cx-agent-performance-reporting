"""Scale run (spec §7): 364 days through the same generator and pipeline, in temporary folders."""

from __future__ import annotations

import time

import pandas as pd
import pytest

from src import generate, pipeline


@pytest.mark.slow
def test_scale_run_364_days(tmp_path):
    raw, out = tmp_path / "raw", tmp_path / "out"
    t = time.perf_counter()
    gen = generate.build("scale")
    generate.write(gen, "scale", overwrite=True, raw_dir=raw)
    t_generate = time.perf_counter() - t
    result = pipeline.run("scale", raw_dir=raw, out_dir=out)

    ad = pd.read_csv(out / "agent_day.csv", dtype={"date": str, "week_start": str})
    assert len(ad) == result["rows"] > 13_000
    assert not ad.duplicated(["employee_id", "date"]).any()
    assert ad["week_start"].nunique() == 52
    assert result["elapsed"] < 60, f"pipeline took {result['elapsed']} s"
    print(f"\nscale: {len(ad):,} agent-day rows | generate {t_generate:.1f} s | pipeline {result['elapsed']:.1f} s")
