# KPI catalog

> **Status:** v2.0 (C03-T13). Final catalog: every KPI with its definition, numerator, denominator, inline SQL, target and real values for the published period (2026-06-29 → 2026-09-27, run `23bef1aa1406`, seed 20261217).
> Rule: every KPI is defined **once**, here, and computed in DuckDB. Google Sheets and Looker Studio only re-aggregate the published numerators and denominators as `SUM(numerator) / SUM(denominator)`.
> Source files: base measures `sql/05_facts.sql`; KPI formulas `sql/06_kpi_views.sql` (macro `kpis()`, applied to every `vw_kpi_*` view). Reference values come from `vw_kpi_total` and `vw_kpi_team_week`/`agg_team_*` and match `reports/analysis/figures.json` (`src/analysis.py`).

## 1. Grain and attribution

**Grain of the fact table (`fct_agent_day`):** one row per `employee_id + date` for every day with any activity (logged time, a contact, a CSAT response or a QA evaluation). Days without activity have no row. A KPI is `NULL` when its denominator is 0.

| Rule | Definition |
|---|---|
| Date | Local date of the agent's site at the event time (`America/Mexico_City` or `America/Bogota`), never the UTC date |
| Agent | `employee_id` resolved through the identity rules in `data_model.md` §3. Unresolved rows are excluded from agent KPIs and counted in data quality |
| Team / supervisor | The team and supervisor valid on that date (team history); for a CSAT response after the agent's termination, the last team the agent had. Stored on the fact row |
| Skill | The agent's skill (voice, digital, blended) from the roster; stored on the fact row and used for skill-level targets |
| Calls | Attributed to the start time of the call; inbound and outbound both count |
| Tickets | A ticket is *touched* by an agent on a date if the agent wrote at least one public reply to it on that date |
| CSAT | Attributed to the agent who handled the surveyed contact, on the **response** date: for a call, the call's agent; for a ticket, the agent of the last `solved` event before the response (reopened tickets). If the contact is not in the data (missing export day, contact before the period), the survey's agent name is used as a fallback and the row is counted in data quality. Otherwise the name is only a cross-check |
| QA | Attributed to the evaluated agent on the **evaluation** date |

## 2. Base measures (published columns)

Each measure is a column of `agent_day.csv` (and of the `data_agent_day` tab). `st`, `ca`, `tk`, `cs`, `qa` are the per-source daily aggregates in `sql/05_facts.sql`; a missing source on a day is `0`.

| Column | Definition | SQL (per employee and local date) |
|---|---|---|
| `logged_sec` | Seconds in any state except *Offline* | `sum(duration_sec) FILTER (WHERE is_logged)` over `int_states` |
| `productive_sec` | Seconds in *Available*, *On Call*, *After Call Work* or *Digital* (`sql/ref_state_catalog.csv`) | `sum(duration_sec) FILTER (WHERE is_productive)` over `int_states` |
| `calls_handled` | Calls with `talk_sec > 0`, inbound and outbound | `count(*) FILTER (WHERE talk_sec > 0)` over `int_calls` |
| `call_handle_sec` | `talk_sec + hold_sec + acw_sec` of handled calls | `sum(talk_sec + hold_sec + acw_sec) FILTER (WHERE talk_sec > 0)` over `int_calls` |
| `tickets_touched` | Distinct tickets with ≥ 1 public reply by the agent that day | `count(DISTINCT ticket_id) FILTER (WHERE event_type = 'public_reply')` over `int_ticket_events` |
| `ticket_replies` | Public replies | `count(*) FILTER (WHERE event_type = 'public_reply')` |
| `tickets_solved` | `solved` events | `count(*) FILTER (WHERE event_type = 'solved')` |
| `contacts` | `calls_handled + tickets_touched` | `m.calls_handled + m.tickets_touched` |
| `interactions` | `calls_handled + ticket_replies` | `m.calls_handled + m.ticket_replies` |
| `csat_responses` | Survey responses | `count(*)` over `int_csat` |
| `csat_satisfied` | Responses with score 4 or 5 | `count(*) FILTER (WHERE satisfied)` |
| `qa_evaluations` | QA evaluations | `count(*)` over `int_qa` |
| `qa_score_sum` | Sum of QA scores (0–100) | `sum(score)` |
| `qa_critical_fails` | Evaluations with `critical_fail = true` | `count(*) FILTER (WHERE critical_fail)` |

## 3. KPIs

Every KPI is one line of the `kpis()` macro (`sql/06_kpi_views.sql`), applied to `fct_agent_day`, `agg_agent_week`, `agg_agent_month`, `agg_team_week`, `agg_team_month` and `agg_total`, so the formula is written once for every grain:

```sql
CREATE OR REPLACE MACRO safe_div(n, d) AS CASE WHEN d IS NULL OR d = 0 THEN NULL ELSE n::DOUBLE / d END;

CREATE OR REPLACE MACRO kpis(t) AS TABLE
SELECT *,
       safe_div(contacts, productive_sec / 3600.0)     AS cph,
       safe_div(interactions, productive_sec / 3600.0) AS iph,
       safe_div(interactions, contacts)                AS ipc,
       safe_div(call_handle_sec, calls_handled)        AS aht_sec,
       safe_div(csat_satisfied, csat_responses)        AS csat_pct,
       safe_div(qa_score_sum, qa_evaluations)          AS qa_score,
       safe_div(qa_critical_fails, qa_evaluations)     AS qa_critical_rate,
       safe_div(productive_sec, logged_sec)            AS productive_pct
FROM query_table(t);
```

| KPI | Definition | Numerator | Denominator | Column | Unit | Better | Target (`targets` tab) | Answers |
|---|---|---|---|---|---|---|---|---|
| CPH — contacts per hour | Contacts handled per productive hour | `contacts` | `productive_sec / 3600` | `cph` | contacts/h | Higher | Skill: voice 5.5, blended 6.5, digital 7.5; team rows 6.5 | BQ1, BQ2, BQ4 |
| IPH — interactions per hour | Interactions per productive hour | `interactions` | `productive_sec / 3600` | `iph` | interactions/h | Higher | none | BQ1 |
| IPC — interactions per contact | Average interactions needed per contact | `interactions` | `contacts` | `ipc` | ratio | Lower | none | BQ1 |
| AHT — average handle time (voice) | Call-weighted average handle time | `call_handle_sec` | `calls_handled` | `aht_sec` | seconds | Lower | 480 s (Aurora 450 s until 2026-08-02, 470 s after) | BQ2, BQ3, BQ4 |
| CSAT % | Share of satisfied survey responses | `csat_satisfied` | `csat_responses` | `csat_pct` | % | Higher | 85 % | BQ2, BQ3 |
| QA score | Evaluation-weighted average QA score | `qa_score_sum` | `qa_evaluations` | `qa_score` | points | Higher | 80 | BQ2, BQ3 |
| QA critical fail rate | Share of evaluations with a critical fail | `qa_critical_fails` | `qa_evaluations` | `qa_critical_rate` | % | Lower | none | BQ2 |
| Productive Time % | Share of logged time spent in productive states | `productive_sec` | `logged_sec` | `productive_pct` | % | Higher | none | BQ1 |

Status of a KPI with a target (`apps_script/Logic.gs`): **On target** if the value reaches the target, **Near** if it is within 5 %, **Off target** otherwise; **No data** if the denominator is 0. Target precedence: agent → team → skill → general, with validity dates (`report_design.md` §3).

### 3.1 Where each KPI is published

| KPI | Google Sheets | Looker Studio |
|---|---|---|
| CPH, AHT, CSAT %, QA score | `daily`, `period`, `scorecard`, `scorecard_week`: value, target, status and streak | Page 1 (scorecards, weekly lines, team table), 2 (status and streaks), 3 (AHT vs QA and CSAT), 4 (CPH and AHT by tenure week) |
| IPH, IPC, Productive Time % | Base measures in `data_agent_day` (no value column) | Page 1 (scorecard and team table) |
| QA critical fail rate | Base measures in `data_agent_day` (no value column) | Not shown; computed in `vw_kpi_*` for analysis |

### 3.2 Reference values — published period (all agents, 13 ISO weeks)

| KPI | Company | Aurora | Boreal | Cedar | Delta | Ember |
|---|---|---|---|---|---|---|
| CPH | 6.58 | 6.31 | 7.54 | 6.18 | 6.47 | 6.42 |
| IPH | 6.78 | 6.41 | 7.90 | 6.31 | 6.69 | 6.63 |
| IPC | 1.03 | 1.02 | 1.05 | 1.02 | 1.03 | 1.03 |
| AHT (s) | 466.3 (07:46) | 453.9 | 425.2 | 478.8 | 474.2 | 490.3 |
| CSAT % | 85.16 | 84.69 | 81.95 | 87.94 | 81.86 | 89.37 |
| QA score | 82.09 | 84.40 | 81.53 | 83.97 | 75.15 | 85.07 |
| QA critical fail rate % | 3.10 | 2.63 | 4.11 | 3.27 | 4.17 | 1.35 |
| Productive Time % | 86.13 | 85.58 | 86.25 | 86.39 | 86.16 | 86.28 |

Company totals behind these values: 159,560 contacts, 164,495 interactions, 86,783 calls, 19,970 CSAT responses (17,006 satisfied), 743 QA evaluations, 56 agents. Differences between teams are mostly channel mix (Boreal has 4 digital and 5 blended agents but only 2 voice; Cedar has no digital agents), not performance (`analysis.md` BQ1).

## 4. Aggregation rule (sum / sum)

Any KPI over a week, month, team or site is `SUM(numerator) / SUM(denominator)` over the agent-day rows in scope. Averaging daily or per-agent KPIs is **not** allowed.

**Example — one agent-week (E1052, week of 2026-08-03, a new hire):**

| Day | Calls | Handle seconds | AHT of the day |
|---|---|---|---|
| 2026-08-04 | 3 | 3,289 | 1,096 s |
| 2026-08-05 | 37 | 22,423 | 606 s |
| 2026-08-06 | 31 | 21,346 | 689 s |

| Method | AHT |
|---|---|
| Average of daily AHT `(1,096 + 606 + 689) / 3` | 797 s ✘ (134 s too high: a 3-call day weighs as much as a 37-call day) |
| Sum / sum `(3,289 + 22,423 + 21,346) / (3 + 37 + 31)` | 663 s ✔ |

The same mistake over the whole period (average of every agent-day AHT vs `vw_kpi_total`): 477.6 s vs 466.3 s for AHT, and 85.50 % vs 85.16 % for CSAT. This is why Sheets and Looker re-aggregate `SUM / SUM` and never use `AVG` on a ratio.

## 5. Data quality measures (published separately)

Not KPIs of agents; they answer BQ5 and travel in `data_quality.csv` (Looker page 5), not in the agent-day table. Definitions and effect on the KPIs: `data_quality.md`.

| Measure | Definition | Published period |
|---|---|---|
| Unresolved rows / interactions | Rows whose agent identifier could not be resolved, per source and day | 698 agent-state, 613 ticket-event, 188 call, 62 CSAT and 14 QA rows (0.27 % of interactions) |
| Duplicate rows removed | Rows dropped by deduplication on the source key, per source and file | 355 calls |
| Summary (totals) rows dropped | Total rows that the platforms append to the export | 93 calls, 92 agent-state |
| Coverage gaps | Days with no file for a daily source | 1 (ticket-events) |
| Unknown state seconds | Seconds in state codes missing from the state catalog | 192,000 s (53.3 h, *Coaching*) |
| Name cross-check mismatches | CSAT rows attributed by contact whose typed name is not a name alias of that agent (checked without validity dates, so a response after the agent's termination still matches) | 321 |
| CSAT name fallbacks | CSAT rows attributed by the survey's agent name because the contact was not found | 26 |

## Change history

| Version | Date | Change |
|---|---|---|
| 0.x | 2026-12-17 | Draft catalog (`C03-T05`, `D-C03-07`, `D-C03-10`); v1.0 after the pipeline (`C03-T08`) |
| 2.0 | 2026-12-19 | Final: inline SQL for every base measure and KPI, targets, where each KPI is published, reference values by team and a real sum/sum example (`C03-T13`) |
