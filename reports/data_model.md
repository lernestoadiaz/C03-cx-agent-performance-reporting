# Data model (DuckDB)

> **Status:** v1.0, built in C03-T08 (`sql/00_macros.sql` … `sql/07_data_quality.sql`, orchestrated by `src/pipeline.py`); tested in C03-T11.
> DuckDB is the only place where cleaning, identity resolution, facts and KPIs are defined. Python orchestrates and publishes; it holds no business logic.

## 1. Layers

```
data/raw/<YYYY-MM>_synthetic-<source>/      (7 sources, never edited)
        │  read_csv (all files, filename kept)
        ▼
stg_*        one view per source: normalized column names, types, totals rows dropped,
             source file kept; no joins
        ▼
ref_*        reference tables: state catalog, site time zones
dim_*        employees, aliases with validity, team history
        ▼
int_*        resolved events: deduplicated, local date, employee_id (nullable)
dq_*         data quality: unresolved, duplicates, coverage, unknown states, name mismatches
        ▼
fct_agent_day           one row per employee_id + date; base measures + team/supervisor as of date
        ▼
vw_kpi_*                KPI views (agent-day, agent-week, team-week, team-month)
        ▼
data/processed/agent_day.csv · data_quality.csv · manifest.json
```

The database file lives in `data/processed/` and is rebuilt from scratch on every run (`*.duckdb` is git-ignored).

## 2. Tables and views

| Object | Grain | Key | Notes |
|---|---|---|---|
| `stg_roster` | employee | `employee_id` | S1 |
| `stg_team_history` | employee × range | `employee_id, valid_from` | S2 |
| `stg_agent_states` | state interval | `phone_login, start_utc` | S3; `hh:mm:ss` → seconds; totals row dropped |
| `stg_calls` | call | `call_id` (not unique yet) | S4; totals row dropped |
| `stg_ticket_events` | ticket event | `event_id` | S5; offset timestamps parsed to UTC |
| `stg_csat` | response | `survey_id` | S6; local time without offset → UTC using the site of the resolved agent (contact first, name fallback) |
| `stg_qa` | evaluation | `evaluation_id` | S7 |
| `ref_state_catalog` | state code | `state` | `is_productive`, `is_logged`; seed file in `sql/` |
| `ref_site_tz` | site | `site` | IANA time zone |
| `dim_employee` | employee | `employee_id` | site, hire and termination dates, skill |
| `dim_alias` | alias × validity | `platform, alias_norm, valid_from` | built from the roster (see §3) |
| `dim_team_history` | employee × range | `employee_id, valid_from` | non-overlapping ranges (tested) |
| `int_states`, `int_calls`, `int_ticket_events`, `int_csat`, `int_qa` | event | source key | deduplicated; `employee_id`, `local_date` |
| `fct_agent_day` | employee × date | `employee_id, local_date` | measures in `kpi_catalog.md` §2; `team`, `supervisor`, `site`, `skill`, `tenure_days` |
| `vw_kpi_agent_day`, `vw_kpi_agent_week`, `vw_kpi_team_week`, `vw_kpi_team_month` | as named | — | KPIs from `kpi_catalog.md` §3, sum / sum |
| `dq_summary` | source × date × issue | — | feeds `data_quality.csv` and BQ5 |

## 3. Identity rules

| Platform | Alias | Normalization | Validity |
|---|---|---|---|
| Telephony (S3, S4) | `phone_login` | lower case, trimmed | `hire_date` → `termination_date` of the employee who holds it (handles reused logins, X8) |
| Helpdesk (S5) | `agent_email` | lower case, trimmed | employment dates |
| CSAT (S6) | display name | see names below | employment dates; cross-check, or fallback when the surveyed contact is not found (`kpi_catalog.md` §1) |
| QA (S7) | evaluated agent name | see names below | employment dates |

**Name normalization:** `Last, First` → `First Last`; strip accents; lower case; collapse spaces. Match on the normalized display name of employees active on the event date. Typos are **not** fuzzy-matched: an unmatched name stays unresolved and is reported. (A manual alias seed file in `sql/` can map known variants; every entry is listed in `data_quality.md`.)

**Resolution is by date:** an alias resolves to the employee whose validity range contains the event's local date. No match, or more than one, leaves `employee_id` NULL and records the row in `dq_summary`.

## 4. Deduplication and coverage

| Source | Unique key | Rule |
|---|---|---|
| S3 states | `phone_login, start_utc, state` | keep one; overlapping intervals of the same login are reported |
| S4 calls | `call_id` | keep the row from the earliest file; count the rest (X5) |
| S5 ticket events | `event_id` | keep one |
| S6 CSAT | `survey_id` | keep one |
| S7 QA | `evaluation_id` | keep one |

**Coverage:** for each daily source, every calendar date in the period must have a file. Missing dates are reported (X6) and never filled.

## 5. Publication and manifest

| Output | Content |
|---|---|
| `agent_day.csv` | `fct_agent_day`: keys, attributes and base measures only (no ratios) |
| `data_quality.csv` | `dq_summary` |
| `manifest.json` | run id, seed, period, generator parameters hash, row counts, and the sum of every measure column in `agent_day.csv` |

Apps Script validates the loaded sheet against the manifest (row count and every measure sum) before writing anything. The reconciliation tests compare Sheets and Looker totals with the same manifest.

## 6. Implementation notes (C03-T08)

| Topic | Rule as built |
|---|---|
| Run | `python -m src.run` (generate + pipeline) or `python -m src.pipeline` (pipeline only); `--period scale` for the 364-day run, written to `data/processed/scale/` |
| Parameters | SQL files use tokens (`${RAW}`, `${START}`, `${END}`, `${SQL_DIR}`, `${HELPDESK_TZ}`) filled by `src/pipeline.py`; session time zone is UTC |
| Alias validity | Timestamped events resolve against `valid_from_utc` / `valid_to_utc` (local midnight of hire date → day after termination, as instants), so the site is not needed before resolution |
| Fact grain | A row exists if the agent had logged time, a call, a ticket reply or solve, a CSAT response or a QA evaluation that day. A customer `reopened` event alone does not create a row |
| Team after termination | `ASOF` join on team history: the team valid on the date, or the last one for a CSAT response after the termination |
| Unknown state codes | Counted as logged, non-productive, and reported (`unknown_state_seconds`) |
| KPI views | `kpis()` table macro applied to `fct_agent_day` and to the `agg_*` views (agent-week, agent-month, team-week, team-month, total) |

| Run (seed 20261217) | Published (91 days) | Scale (364 days) |
|---|---|---|
| `agent_day.csv` rows | 3,702 | 14,883 |
| Generate + pipeline | ~11 s + ~2 s | ~49 s + ~6 s |
