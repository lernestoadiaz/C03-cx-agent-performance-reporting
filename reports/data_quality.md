# Data quality

> **Status:** v1.0 (C03-T12). Published period 2026-06-29 → 2026-09-27, run `23bef1aa1406`.
> Source: `data/processed/data_quality.csv` (the `dq_summary` table, also in the `data_quality` tab of the sheet and on page 5 of the dashboard). Every figure here is in `reports/analysis/figures.json` (`data_quality` and `bq5`), produced by `python -m src.analysis`.
> Rules: identity, deduplication and coverage in `data_model.md` §3–§4; the defects the generator plants in the exports (X1–X10) in `data_generation.md` §5. The effect of each defect on the KPIs is in `analysis.md` (BQ5).

## 1. Controls

| Control | Where | What happens to a failing row |
|---|---|---|
| Column names normalized (spaces, Title Case, snake case, UTF-8 BOM) | `stg_*` | Read correctly; nothing is dropped (X10) |
| Totals rows at the end of each file | `stg_agent_states`, `stg_calls` | Dropped and counted (X4) |
| Time zones: UTC, local with offset, local without offset | `stg_*` → `int_*` | Converted to the agent's site local date before any count (X3) |
| Duplicate rows on the source key | `int_*` | One kept (earliest file), the rest counted (X5) |
| Identity: alias valid on the event's date | `dim_alias` → `int_*` | Unresolved rows keep `employee_id` NULL, are excluded from agent KPIs and counted per identifier and day (X1, X2, X8, X9) |
| Daily file present for every date | `dq_summary` | Gap reported, never filled (X6) |
| State code in the catalog | `ref_state_catalog` | Unknown code counted as logged, non-productive, and its seconds reported (X7) |
| CSAT typed name vs the agent of the surveyed contact | `int_csat` | Attributed by contact; the mismatch is counted |
| Published table vs manifest | Apps Script *Refresh report* | Refresh stops if rows, checksums or any measure sum differ |
| Sheet vs DuckDB, row by row | `src/reconcile.py`, `tests/test_reconciliation.py` | Test fails until the sheet is refreshed (`reports/reconciliation/`) |

## 2. Row flow

| Source | Staging rows | Clean rows | Difference |
|---|---|---|---|
| Roster | 56 | 56 employees | — |
| Team history | 68 | 68 ranges for 56 employees | — |
| Agent states | 290,973 | 290,881 | −92 totals rows |
| Calls | 87,419 | 86,971 | −93 totals rows, −355 duplicates (re-exported file of 2026-07-19) |
| Ticket events | 177,646 | 177,646 | — (one day has no file) |
| CSAT | 20,032 | 20,032 | — |
| QA | 757 | 757 | — |

The published table has 3,702 agent-day rows (one per `employee_id + date`, checked by the tests and by the sheet).

## 3. Identity resolution

Identity is built from the roster only: 56 employees × 3 platforms (phone login, helpdesk email, display name) = 168 aliases, each valid from the hire date to the termination date. No manual alias overrides are used (`sql/ref_alias_overrides.csv` is empty), and names are never fuzzy-matched.

| Source | Identifier | Resolved |
|---|---|---|
| Agent states | phone login | 99.76 % |
| Calls | phone login | 99.78 % |
| Ticket events | agent email | 99.65 % |
| CSAT | agent of the contact (typed name as fallback) | 99.69 % |
| QA | typed name of the evaluated agent | 98.15 % |

**What stays unresolved, and why:**

| Identifier | Rows | Cause |
|---|---|---|
| `ext.contractor01` (phone login) | 698 state rows, 188 calls | Contractor active between 2026-08-28 and 2026-09-12 who is not in the roster (X9) |
| `contractor01@partner.example.com` | 613 ticket events | Same contractor in the helpdesk |
| `Teresa Ríos` and 3 typed variants | 61 CSAT responses | Customers of the contractor's contacts: the contact resolves to no employee, and the name is not in the roster |
| 14 names with swapped letters (e.g. `Julia Ibñáez`) | 14 QA evaluations | Typing errors (X2); one evaluation each |
| `Óscar Moralse` | 1 CSAT response | Contact missing (ticket file of 2026-08-08) and typed name with a typo |

**Reused login (X8).** The phone login `clara01` belonged to E1001 until 2026-08-03 and to the new hire E1051 from 2026-08-17. Because aliases resolve by validity dates, E1001's 1,122 calls and E1051's 761 calls stay with the right person.

**Typed names (X2).** After normalization (`Last, First` → `First Last`, accents removed, lower case), 1.9 % of CSAT responses and 1.85 % of QA evaluations do not match a roster name. Matching the text as typed would have left 17.5 % and 18.0 % unmatched.

## 4. Duplicates, coverage and states

| Check | Result | Handling |
|---|---|---|
| Duplicate rows | 355 calls in `calls_2026-07-19_reexport.csv` | Kept once (earliest file) |
| Totals rows | 93 rows in the calls files, 92 in the state files | Dropped |
| Coverage gaps | Ticket events, 2026-08-08 (Saturday) | Reported, not filled. That day digital and blended agents show productive *Digital* time with no tickets, so their CPH for the day and week is understated (`analysis.md`, BQ5) |
| Unknown state codes | `Coaching`, from 2026-08-18: 192,000 s (53.3 h) | Counted as logged, non-productive. Decision for the state catalog: add `Coaching` as non-productive (current effect) or as its own category |

## 5. CSAT attribution

| Attribution | Responses | Meaning |
|---|---|---|
| By contact, typed name matches | 19,623 | Normal case |
| By contact, typed name does not match | 321 | Typing errors in the survey tool; the contact decides |
| By typed name (contact not found) | 26 | 15 in the first three days (contacts handled before the period) and 11 on 2026-08-08/09 (missing ticket file) |
| Unresolved | 62 | 61 for the contractor, 1 typo with a missing contact (see §3) |

Attributing every response by typed name instead would move no response to a different agent, but would leave 383 (1.9 %) without an agent.

## 6. Reconciliation across layers

The sheet shows exactly what DuckDB computed: rows, distinct keys, the 14 measure sums and a row-level SHA-256 are identical for `data_agent_day`, `scorecard`, `scorecard_week` and `data_quality` (21/21 checks; `reports/reconciliation/README.md`). On 2026-12-18 the public sheet was also read without signing in: 3,702 rows with unique keys, and every total and per-team sum equals the manifest. The dashboard uses the same measures with `SUM / SUM` calculated fields.

## 7. Reading the data quality output

- `data_quality.csv` has one row per source, check and (where it applies) date, with the affected identifier in `detail`. `resolved_share` is per source for the whole period.
- A Team Lead does not need to act on these rows. The data owner reviews them after every run. New unresolved identifiers mean a roster update (a new hire or contractor), typos in the QA tool mean a correction at the source, and a coverage gap means requesting the missing export and running again.
- KPIs are never patched by hand: the fix goes to the source or to the reference data (roster, state catalog, alias overrides), and the pipeline runs again.
