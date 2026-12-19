# Report design (Google Sheets + Looker Studio)

> **Status:** design v0.3 (C03-T06, revised after the E2 review; implementation notes added in C03-T09). Apps Script built in `apps_script/`; Looker Studio in C03-T10.
> Split of responsibilities: KPIs are defined only in DuckDB (`kpi_catalog.md`). Apps Script loads and validates the published table, applies targets and builds the presentation. Looker Studio reads the sheet.

## 1. Data flow

```
pipeline (Python + DuckDB) ──► agent_day.csv + data_quality.csv + manifest.json
                                         │ uploaded to a Drive folder (manual, no credentials in Python)
                                         ▼
Google Sheets ── menu "Refresh report" (Apps Script)
   1. read the three files from Drive
   2. validate against manifest (rows, every measure sum) ── fail → stop, write load_log, change nothing
   3. write data_agent_day, data_quality and manifest in one batch each
   4. resolve the target in force for every agent-day × KPI → scorecard
   5. aggregate agent-week and team-week (sum / sum), resolve period targets and streaks → scorecard_week
   6. rebuild the period reports
                                         ▼
Looker Studio ── data sources: scorecard, scorecard_week, data_quality, manifest
```

A feasibility test (C03-T03) loaded 13,000 rows × 30 columns with manifest validation in ~20 s, far under the 6-minute Apps Script limit; writing is the slow step, so every tab is written in one `setValues` call. At 364 days the two large tabs (`data_agent_day`, `scorecard`) hold ~13,000 rows each: ~40 s by the same measure.

## 2. Google Sheets tabs

| Tab | Who | Editable | Content |
|---|---|---|---|
| `How to use` | everyone | no | What each tab is, how to refresh, KPI definitions link |
| `targets` | Team Leads, Head of Ops | **yes** | Target rules (§3); data validation on every column |
| `daily` | Team Leads | filter cells only | One team, one date: agent rows with KPIs and traffic lights |
| `period` | Team Leads, Head of Ops | filter cells only | Team or agent × ISO week or calendar month, sum / sum, traffic lights and streak of weeks on/off target (BQ2) |
| `scorecard` | Looker Studio | no (generated) | Agent-day rows: base measures + target and status per KPI |
| `scorecard_week` | Looker Studio, `period` tab | no (generated) | Agent-week and team-week rows: summed measures, KPIs (sum / sum), period target, status and streak of consecutive weeks on/off target per KPI (BQ2) |
| `data_agent_day` | script | protected | Loaded `agent_day.csv` |
| `data_quality` | script | protected | Loaded `data_quality.csv` |
| `manifest` | script | protected | Loaded `manifest.json` as key/value rows (run id, seed, period, rows, measure sums) |
| `load_log` | analyst | no | One row per refresh: time, run id, rows, validation result, duration |

Protected tabs can only be edited by the owner; the public link is read-only.

## 3. Targets

**Rule table (`targets` tab):**

| Column | Values |
|---|---|
| `level` | `agent`, `team`, `skill` or `general` |
| `key` | `employee_id` for agent, team name for team, `voice` / `digital` / `blended` for skill, empty for general |
| `kpi` | CPH, AHT, CSAT %, QA score (from the catalog) |
| `target` | number |
| `valid_from` | date (inclusive) |
| `valid_to` | date (inclusive) or empty = open |
| `set_by`, `note` | free text |

**Precedence:** for an agent-day and KPI, the target is the first rule found in this order, each one valid on that date:
1. `agent` rule for that employee;
2. `team` rule for the team the agent belonged to **on that date** (team history);
3. `skill` rule for the agent's skill;
4. `general` rule.

Team rows (team-week) have no agent: they use `team` → `general`. The `skill` level exists because CPH is not comparable across channels (a voice agent handles ~5.7 contacts per productive hour, a digital agent ~7.8 with the generator's parameters); a single CPH target would mark nearly every voice agent off target.

Overlapping rules at the same level and key are rejected at refresh time and reported in `load_log`.

**Period rule:** a weekly or monthly KPI is compared with the target in force on the **last day of the period that has activity** for that agent or team. Reason: simple to explain to a Team Lead and stable when a target changes mid-period; the change shows up in the next period.

**Traffic light** (direction from the catalog):

| Status | Higher is better (CPH, CSAT %, QA) | Lower is better (AHT) |
|---|---|---|
| 🟢 On target | value ≥ target | value ≤ target |
| 🟡 Near | target × 0.95 ≤ value < target | target < value ≤ target × 1.05 |
| 🔴 Off target | value < target × 0.95 | value > target × 1.05 |
| ⚪ No data | denominator = 0 | denominator = 0 |

The colour is paired with the text label (accessibility: not colour-only).

**Implementation notes (C03-T09):**
- A fifth status, ⚪ *No target*, appears when no rule is in force for that date (the report still loads). *No data* = denominator 0.
- CSAT % targets are stored as fractions and shown as percentages (type `85%`). Every refresh also rejects: unknown level or KPI, missing key, non-numeric target, `valid_to` before `valid_from`, and overlaps.
- Streaks (`<kpi>_weeks_off`, `<kpi>_weeks_on`) count consecutive weeks *with data and a target*. A week with *No data* or *No target* neither extends nor breaks a streak (its cells stay empty); *Near* breaks both. Reason: QA has ~1 evaluation per agent per week, so most weeks have no QA data.
- Dates are written as Sheets serial numbers (no time-zone conversion); `scorecard` and `scorecard_week` carry plain status text, and the human tabs (`daily`, `period`) add the icon.
- The `period` month view is aggregated in the script from `data_agent_day` with the same functions; streaks exist only for weeks.
- Manifest checks at refresh: rows, SHA-256 of both CSVs, every measure sum overall and per team, duplicate agent-days, dates inside the period.
- Seed targets include two demos: team Aurora AHT 450 s until 2026-08-02 then 470 s; agent E1001 CPH 5.0 from 2026-08-10. Delete them before using the report for real decisions.

**Seed targets (general level)** — starting values; recalibrated after the generator is built (C03-T07) so that the planted stories produce a mix of on/near/off:

| KPI | Rule | Target |
|---|---|---|
| CPH | skill = voice | ≥ 5.5 |
| CPH | skill = digital | ≥ 7.5 |
| CPH | skill = blended | ≥ 6.5 |
| CPH | general (team rows) | ≥ 6.5 |
| AHT | general | ≤ 480 s |
| CSAT % | general | ≥ 85 % |
| QA score | general | ≥ 80 |

The seed rules also include one team-level rule and one agent-level rule with a mid-period change of validity, used by the precedence tests (spec §7).

## 4. Looker Studio pages

| Page | Audience | Content | BQ |
|---|---|---|---|
| 1. Overview | Head of Ops | Scorecards (CPH, AHT, CSAT %, QA); weekly trend by team; filters: site, team, date range | BQ1 |
| 2. Target attainment | Head of Ops, TLs | From `scorecard_week`: table team × KPI with status; agents off target ≥ 2 consecutive weeks | BQ2 |
| 3. Speed vs quality | Head of Ops | Scatter AHT vs QA and vs CSAT % per agent (minimum volume filter) | BQ3 |
| 4. New hire ramp | Head of Ops | CPH and AHT by tenure week, cohort vs peers (same team and skill, same ISO week) | BQ4 |
| 5. Data quality | Analyst | Manifest values, unresolved rows, duplicates removed, coverage gaps by source | BQ5 |

Every ratio in Looker is a calculated field `SUM(numerator) / SUM(denominator)` over `scorecard` or `scorecard_week`; statuses and streaks are read from `scorecard_week`, never recomputed in Looker; no field uses Looker's default `AVG` on a ratio. Cut order if time runs short (spec §10): page 5 → page 4 (their answers stay in `analysis.md`).

## 5. Apps Script source control

Code is kept in `apps_script/` and synced with **clasp** (`clasp push`). The clasp login token lives in the user's home folder (`.clasprc.json`), never in the repo; `.clasp.json` holds only the script id. Fallback if clasp setup fails: copy the `.gs` files by hand after each change and note the version in `load_log`.
