# Contact center performance reporting: from raw platform exports to reconciled KPIs

**English** · [Español](README.es.md)

> A reproducible pipeline (Python + DuckDB) that merges seven messy exports from a synthetic support operation into one agent-day table, publishes it to a Google Sheets report with targets and traffic lights, and to a public Looker Studio dashboard. Every layer is reconciled: 21 of 21 checks pass on the published period and on a 364-day scale run.

![Looker Studio dashboard, overview page](assets/01_looker_overview.png)

*Portfolio project. The scenario is fictional and all data is synthetic.*

## Ask

**Scenario.** A fictional e-commerce support operation: about 50 active agents in 5 teams and 2 sites (UTC−6 and UTC−5), two channels (voice; digital = email tickets and chat), and 13 full ISO weeks of history (2026-06-29 → 2026-09-27).

**The problem.** Every morning the analyst downloads seven exports from different platforms, joins them by hand and builds yesterday's report. Each platform identifies agents differently, timestamps are in different zones, and team averages are averages of averages. The report is slow, cannot be audited, and Team Leads do not trust the ratios.

**The task.** Replace that report with an automated, reconciled one:
- one command builds the agent-day table from the raw exports;
- one button in Google Sheets (*Refresh report*) loads it, validates it against a manifest, and applies targets that Team Leads can edit;
- Looker Studio gives the executive view.

**Success measure.** The report refreshes with one manual step. Sheets and Looker totals match the engine. Every KPI has one definition in the [KPI catalog](reports/kpi_catalog.md).

**Stakeholders.**

| Stakeholder | Needs | Cadence | Where |
|---|---|---|---|
| Head of Support Ops | Trend by team, target attainment, trade-offs, data risk | Weekly / monthly | Looker Studio |
| Team Leads (×5) | Agent performance against target; edit their team's targets | Daily / weekly | Google Sheets |
| Operations analyst (data owner) | Reproducible pipeline, reconciliation, data quality | Every run | DuckDB + manifest |

**Business questions**

| ID | Question | Answered in |
|---|---|---|
| BQ1 | How do productivity (CPH, IPH, Productive Time %) evolve by agent, team and week? | [analysis](reports/analysis.md) · dashboard p. 1 |
| BQ2 | Who meets the CPH, AHT, CSAT and QA targets, and for how many consecutive weeks? | [analysis](reports/analysis.md) · Sheets *Period report* · dashboard p. 2 |
| BQ3 | Do the fastest agents sacrifice quality? | [analysis](reports/analysis.md) · dashboard p. 3 |
| BQ4 | How many weeks does a new hire take to reach 90 % of peer CPH and ≤ 110 % of peer AHT? | [analysis](reports/analysis.md) · dashboard p. 4 |
| BQ5 | How much would the KPIs change if the data problems were ignored? | [data quality](reports/data_quality.md) · dashboard p. 5 |

**Answers in brief**

- **BQ1.** Stable. Company CPH is 6.58. Weekly CPH stays within 6.59–6.73 once the new hires and one day with a missing export are set aside. Team differences come from channel mix, not performance.
- **BQ2.** Boreal meets CPH and AHT in all 13 weeks. Delta is off QA in 8 of 13 weeks (75.1 against 83.8 for the other teams). Cedar's CPH is off in 7 weeks because its single team target ignores its voice and blended mix.
- **BQ3.** Moderately. Slower handle time goes with higher CSAT (Spearman 0.40). The faster half of agents scores about 82 % CSAT; the slower half about 89 %.
- **BQ4.** About nine weeks for the median new hire under a 90 % / 110 % standard. This depends on the threshold: 4–5 weeks under 80–85 % / 115–120 %. See the sensitivity table in the [analysis](reports/analysis.md#bq4--new-hire-ramp).
- **BQ5.** Unresolved identities barely matter (0.27 % of interactions). Export defects do: a totals row doubles AHT, a re-exported file inflates one day's CPH by 48 %, and matching names as typed loses 18 % of CSAT and QA records.

## Prepare

**Source.** Synthetic. No public dataset offers agent-level QA scores and state logs with the same structure, and the licence of the candidate ticket/CSAT data could not be verified. The generator (`src/generate.py`) runs with a fixed seed and documents every parameter in [data generation](reports/data_generation.md).

**Seven exports**, each with its own identifiers, time zones and export habits:

| Export | Identifies the agent by | Notes |
|---|---|---|
| Roster | Employee ID, aliases per platform | 56 employees, hires and leavers |
| Team history | Date ranges (team and supervisor) | 68 ranges |
| Agent states | Phone login | Includes a totals row at the end |
| Calls | Phone login | Includes a totals row; one re-exported day |
| Ticket events | Email | One day missing |
| CSAT | Agent of the surveyed contact; typed name | Names typed by hand |
| QA evaluations | Typed name | 757 evaluations |

**Defects planted on purpose (X1–X10):** aliases, time zones, totals rows, a duplicated export, a missing day, a new state code (`Coaching`), a reused login, a contractor outside the roster, typed names, and column-name variants. The full list is in [data generation](reports/data_generation.md).

**Planted stories (P1–P7).** The generator introduces patterns on purpose: a team with low QA (P1), a supervisor change mid-period (P2), a planted fast-agent group (P5), a new-hire ramp (P4), an agent moving team (P3), and the weighted-vs-average trap (P7). The claim is not that they are discovered; it is that the pipeline and the analysis recover them.

## Process

The pipeline is layered in DuckDB (SQL in [`sql/`](sql/)) and publishes two CSVs and a manifest.

```
raw exports ──► stg_* (parse, normalize names, convert time zones, drop totals rows)
            ──► ref_*/dim_alias (roster, aliases valid by date, team history)
            ──► int_* (identity resolved by date; duplicates removed; missing days reported)
            ──► fct_agent_day (one row per employee + local date)
            ──► vw_kpi_* (KPIs as SUM(numerator) / SUM(denominator))
            ──► agent_day.csv · data_quality.csv · manifest.json
            ──► Google Sheets (Apps Script: validate against manifest, targets, traffic lights)
            ──► Looker Studio (connected to the sheet)
```

**Identity.** Rows are attributed to an agent by the alias valid on the event's date. Resolved coverage by source: agent states 99.76 %, calls 99.78 %, ticket events 99.65 %, CSAT 99.69 %, QA 98.15 %. Unresolved rows are counted and excluded from agent KPIs: 0.27 % of interactions, mostly one contractor outside the roster ([data quality](reports/data_quality.md#3-identity-resolution)).

**KPIs.** Eight KPIs built from 14 measures. Ratios are always re-aggregated from their numerator and denominator (never averaged). Full definitions, SQL and values are in the [KPI catalog](reports/kpi_catalog.md).

**Manifest.** The published run is checked before Sheets accepts it. Counts and sums come from the same DuckDB run:

| Field | Value |
|---|---|
| Run ID | `23bef1aa1406` (seed `20261217`) |
| Period | 2026-06-29 → 2026-09-27 (13 ISO weeks) |
| Agent-day rows | 3,702, one per `employee_id + date` (no duplicates) |
| Contacts · interactions | 159,560 · 164,495 |
| Calls handled · call handle seconds | 86,783 · 40,465,702 |
| Tickets touched · replies · solved | 72,777 · 77,712 · 45,374 |
| Logged · productive seconds | 101,366,880 · 87,309,480 |
| CSAT responses · satisfied | 19,970 · 17,006 |
| QA evaluations · score sum · critical fails | 743 · 60,991 · 23 |

**Reconciliation.** Sheets and Looker are checked against DuckDB row by row: row counts, distinct keys, the 14 measure sums, and a SHA-256 of every row of each tab. Ratios are recalculated from sum/sum and must match within display rounding. Result: 21 of 21 checks pass, on the published period and on the scale run ([details](reports/reconciliation/README.md)).

**Calculation pitfall (P7).** Company AHT is 466.3 s when weighted by calls. Averaging each agent's daily AHT instead gives 477.6 s (+11.3 s, +2.4 %). The gap is largest for new hires with few, long early calls. This is why the report never averages ratios.

## Analyze

Findings are in [`reports/analysis.md`](reports/analysis.md); each figure is in [`reports/analysis/figures.json`](reports/analysis/figures.json) and is regenerated from the run by `python -m src.analysis --check`.

- **Productivity is stable.** The weekly CPH series moves between 6.38 and 6.70. The two dips are explained: the 5-hire cohort starts in *Training* (week of 2026-07-27), and one day has no ticket export (2026-08-08).
- **Delta's QA gap is real (P1).** 75.1 against 83.8 for the other teams, never on target, and its CSAT is the lowest (81.9 %). Its critical-fail rate is close to Boreal's, so the gap is in the overall score.
- **Low CSAT sits in a few agents.** Without its three lowest-CSAT agents, every team's CSAT rises 4.7–8.2 points.
- **Cedar's CPH is a target problem.** Both its voice (5.70) and blended (6.54) agents meet their own skill targets, but the single 6.5 team target does not reflect its mix.
- **Speed and quality (BQ3).** The five fastest agents (P5) average 363 s AHT against 481 s for the rest, with lower CSAT (82.6 % vs 85.9 %). Speed is not always a quality cost, so AHT should be read with CSAT and QA.
- **New-hire ramp (BQ4).** CPH climbs from 65 % to 93 % of peers and AHT falls from 158 % to 104 % over nine weeks. Under the 90 % / 110 % standard, the median hire qualifies in week 9. The threshold is a policy choice, so the answer moves with it.

**Charts.**

| Target attainment (p. 2) | Speed vs quality (p. 3) |
|---|---|
| ![Target attainment](assets/02_looker_target_attainment.png) | ![Speed vs quality](assets/03_looker_speed_vs_quality.png) |

| New hire ramp (p. 4) | Data quality (p. 5) |
|---|---|
| ![New hire ramp](assets/04_looker_new_hire_ramp.png) | ![Data quality](assets/05_looker_data_quality.png) |

## Share

- **Google Sheets report (read-only, public):** [open the sheet](https://docs.google.com/spreadsheets/d/1QMRJ2WhKco2LJwY8VGyWhrSiimJX1HLCqmCsLfzaME0/edit). Ten tabs: daily scorecard, period report, weekly scorecard, targets, data quality, load log, and the agent-day data. The *Refresh report* menu rebuilds it from the published CSV uploaded to Drive.
- **Looker Studio dashboard (public, no sign-in):** [open the dashboard](https://datastudio.google.com/reporting/9873ad89-1651-4b35-ac7e-53d3df5d27ed). Five pages: Overview, Target attainment, Speed vs quality, New hire ramp, Data quality.
- **Team filter and week selector** (GIFs):

![Team filter](assets/10_looker_team_filter.gif) ![Week selector](assets/11_looker_week_selector.gif)

| Sheets: targets | Sheets: daily scorecard |
|---|---|
| ![Targets tab](assets/06_sheets_targets.png) | ![Daily scorecard](assets/07_sheets_daily_scorecard.png) |

More evidence in [`assets/`](assets/): the period report (`08`) and the load log (`09`).

**Scale.** The same pipeline runs on 364 days (14,883 agent-day rows and 3,015 weekly rows):

| Layer | Time |
|---|---|
| Generator (seven exports) | 38.9 s |
| DuckDB pipeline | 6.0 s |
| Sheets *Refresh report* | 69.6 s (Apps Script limit: 360 s) |

The published period refreshes in 22.4 s, so the scale run needs about 3× the time for 4× the rows. Writes dominate.

## Act

### Recommendations

Each recommendation lists the alternatives considered. The data supports the direction; the final choice depends on the client's policies.

1. **Weight the team CPH target by channel mix (Cedar).**
   - *Recommended:* a team target equal to the skill targets weighted by each team's agent-hours. Fair across mixes; explainable in one sentence.
   - *Alternative A:* drop the team row and show only skill targets. Simpler, but loses the team view that Team Leads use.
   - *Alternative B:* keep the single 6.5 target. No change, but Cedar stays off target for reasons unrelated to performance.
2. **Calibrate QA before coaching (Delta).**
   - *Recommended:* run a calibration session on the QA form with Delta's evaluators and a sample of their scored contacts, then coach the three lowest-scoring agents.
   - *Alternative A:* coach agents first. Faster to start, but the gap may come from how evaluators score, not from the agents.
   - *Alternative B:* lower Delta's QA target. Hides the gap rather than explaining it.
3. **Read AHT with a quality gate.**
   - *Recommended:* keep the AHT target but count it as on target only when CSAT ≥ 85 % and QA ≥ 80.
   - *Alternative A:* keep AHT ≤ 480 s alone. Rewards speed, which BQ3 shows can cost CSAT.
   - *Alternative B:* drop AHT for digital and blended agents, who do not have calls. Clean, but leaves blended voice work unmeasured.
4. **Agree the ramp standard with the client before using BQ4.**
   - *Recommended:* ask the client for its own CPH and AHT thresholds and a horizon. Show the sensitivity table alongside the result.
   - *Alternative A:* keep 90 % / 110 %. Defensible, but the answer moves from 4 to 9 weeks with the threshold.
   - *Alternative B:* compare with the skill's median across the whole operation instead of same-team peers. Bigger groups, but mixes teams with different customer loads.
5. **Enforce the export contract at the source.**
   - *Recommended:* ask each platform to drop totals rows, stop re-exporting finished days, and keep one agent identifier. The pipeline keeps detecting violations, but it should not have to.
   - *Alternative A:* keep correcting in the pipeline. Works today, but each new defect needs code.
   - *Alternative B:* alert on a missing daily file. Useful, but automated alerts are out of scope for this case.
6. **Decide how to classify the `Coaching` state.**
   - *Recommended:* add it as its own non-productive category. It is not productive work, and reporting it separately keeps coaching time visible.
   - *Alternative A:* treat it as productive. Raises Productive Time from 86.13 % to 86.32 % (small effect, but it would count coaching as handling time).
   - *Alternative B:* leave it as unknown (current behaviour: counted as logged, non-productive, reported in data quality).
7. **Attribute CSAT by contact ID, not by typed name.**
   - *Recommended:* ask the survey tool to send the contact ID. The typed name is then only a cross-check.
   - *Alternative A:* match by name. Loses 18 % of responses on typing variants alone, as BQ5 shows.
   - *Alternative B:* keep matching by name with normalization. Works for this data, but depends on how people type.

### Next steps

1. Get the client's own targets and ramp standard, and replace the seed values in the targets tab.
2. Run the QA calibration session for Delta and check the result in the next quarter.
3. Publish a second run with real export samples to test the pipeline outside synthetic data.

### Additional data that would change the analysis

- **Queue data** (offered volume, abandon rate, service level): needed to measure capacity, which this case does not model.
- **Schedule adherence and occupancy:** to separate agents who are idle from those who are busy and slow.
- **QA calibration records and evaluator IDs:** to tell agent quality apart from evaluator bias (the P1 question).
- **Four or more quarters of history:** the streaks and ramps here are cut at 13 weeks; seasonality needs at least one full year.
- **Coaching logs and outcomes:** to test whether coaching changes CSAT and QA, not only to describe where the gaps are.

## How to run

```powershell
git clone https://github.com/lernestoadiaz/C03-cx-agent-performance-reporting.git
cd C03-cx-agent-performance-reporting
python -m venv .venv
.venv\Scripts\activate           # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m src.run                # generates the seven exports and runs the pipeline (about 12 s)
python -m src.analysis --check   # recomputes every figure in reports/analysis.md
python -m pytest                 # 58 Python tests
node --test tests/apps_script/logic.test.mjs   # 13 tests of the Apps Script logic (Node.js)
```

Requires Python 3.12 or newer (tested on 3.15). `python -m src.run --period scale` runs the 364-day check.

**Google Sheets and Looker.** The published CSV and manifest are uploaded to Drive; the *Refresh report* menu in the sheet loads them. Apps Script code is in [`apps_script/`](apps_script/) and is synchronized with `clasp`. No Google credentials are needed in Python.

## Project structure

```
src/            generator, pipeline, analysis, reconciliation
sql/            DuckDB layers and KPI views (00–07)
apps_script/    Google Sheets report: validation, targets, traffic lights, tabs
tests/          pytest and Node tests
reports/        data generation, data model, data quality, KPI catalog, analysis, design, reconciliation
assets/         screenshots and GIFs
data/raw/       generated exports (not in the repo; reproduced by src.run)
data/processed/ published agent-day table, manifest, data quality
```

## Limitations

- **Synthetic data.** The parameters are plausible ranges chosen by the author. The figures describe the generator; the method (integration, identity, weighting, reconciliation) is the deliverable.
- **One quarter.** Streaks and ramps are cut at 13 weeks. The scale run checks volume, not these answers.
- **Small QA samples.** About 13 evaluations per agent per quarter. Use team-level QA or longer periods.
- **Association, not cause.** BQ3 shows a relationship between speed and quality, not that slowing down would raise CSAT.
- **BQ4 thresholds are a convention.** 90 % / 110 % is a design choice, not a measured standard.

## Inspiration

Inspired by recurring reporting challenges I have worked on as an Ops Intelligence Analyst in a multi-channel support operation. All data in this project is synthetic. No employer, client, or real data is represented.

## Tools

Python (numpy, pandas) · DuckDB (SQL) · pytest · Node.js (tests of the Apps Script logic) · Google Sheets + Apps Script · clasp · Looker Studio

## License

Code and generated data: MIT.

## About

Luis Acosta — Data & BI Analyst.
