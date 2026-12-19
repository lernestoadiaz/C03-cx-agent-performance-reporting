# Reconciliation: Google Sheets vs DuckDB

The report must show exactly what the engine computed (spec §7: identical counts and sums; ratios within 0.01).

## Method
1. `tests/sheet_fingerprint.js` runs in a browser tab of the report and reads the tabs `manifest`, `data_agent_day`, `scorecard`, `scorecard_week` and `data_quality` as CSV. It changes nothing.
2. For each tab it builds a fingerprint: row count, distinct `employee_id + date`, the sum of each of the 14 measures, and a SHA-256 of the sorted rows (key columns + integer measures).
3. `python -m src.reconcile --sheet <fingerprint>.json` builds the same fingerprint from DuckDB (`fct_agent_day`, `vw_kpi_agent_week`, `vw_kpi_team_week`, `data_quality.csv`) and compares them.
4. Ratios (CPH, AHT, CSAT %, QA) are recalculated as sum/sum from each row's measures and compared with the value shown in the sheet, within its display rounding. Looker Studio uses the same measures with sum/sum calculated fields.

Measures are integers, so equal hashes mean every row and every total is identical.

`tests/test_reconciliation.py` compares the saved fingerprint against a fresh pipeline run, so any change to the engine fails the tests until the sheet is refreshed again.

## Result: published period (2026-06-29 → 2026-09-27)
Fingerprint: `sheet_fingerprint_published.json` (run `23bef1aa1406`).

| Check | DuckDB | Sheet | Result |
|---|---|---|---|
| Agent-day rows (`data_agent_day`, `scorecard`) | 3,702 | 3,702 | Identical |
| Distinct `employee_id + date` | 3,702 | 3,702 | Identical |
| 14 measure sums (e.g. contacts 159,560; CSAT 17,006 / 19,970) | manifest | sheet | Identical |
| Row-level hash, agent-day | `00950477…` | `00950477…` | Identical |
| Weekly rows (agent / team) | 688 / 65 | 688 / 65 | Identical |
| Row-level hash, weekly | `f9375940…` | `f9375940…` | Identical |
| Data quality rows and hash | 86, `f65c837d…` | 86, `f65c837d…` | Identical |
| Ratios checked against sum/sum | 13,028 values | — | 0 outside display rounding, 0 null mismatches |

21 of 21 checks pass.

## Scale run (364 days, 2025-09-29 → 2026-09-27)
Run in a copy of the report, so the public dashboard keeps the published period. Fingerprint: `sheet_fingerprint_scale.json` (run `d17ab7a4432f`).

| Layer | Rows | Time |
|---|---|---|
| Generator (7 exports) | — | 38.9 s |
| DuckDB pipeline | 14,883 agent-day | 6.0 s |
| Google Sheets *Refresh report* | 14,883 agent-day + 3,015 weekly | 69.6 s (Apps Script limit: 360 s) |

Refresh phases (s): read 4.3, validate 0.6, compute 0.6, write `data_agent_day` 19.3, write `scorecard` 29.4, write `scorecard_week` 7.6, other tabs and protection 7.6. Writing dominates; 4× the rows took 3.1× the time of the published refresh (22.4 s).

Reconciliation at scale: 21 of 21 checks pass (rows, distinct keys, 14 measure sums, row-level hashes of agent-day, weekly and data quality; 52,556 ratios within display rounding).
