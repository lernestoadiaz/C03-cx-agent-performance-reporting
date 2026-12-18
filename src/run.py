"""One command from scratch (spec §7): generate the raw exports, then run the DuckDB pipeline.

Usage (from the case folder):
    python -m src.run                    # published period
    python -m src.run --period scale     # 364-day scale run; prints rows and timings
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time

from . import config as C
from . import pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--period", choices=sorted(C.PERIODS), default="published")
    parser.add_argument("--seed", type=int, default=C.MASTER_SEED)
    args = parser.parse_args()

    t = time.perf_counter()
    subprocess.run([sys.executable, "-m", "src.generate", "--period", args.period, "--seed", str(args.seed),
                    "--overwrite", "--quiet"], check=True)
    t_gen = time.perf_counter() - t

    result = pipeline.run(args.period)
    print(f"[{args.period}] generate: {t_gen:.1f} s | pipeline: {result['elapsed']:.1f} s | "
          f"agent_day rows: {result['rows']:,} | run_id: {result['manifest']['run_id']}")


if __name__ == "__main__":
    main()
