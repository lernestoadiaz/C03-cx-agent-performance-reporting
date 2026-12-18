# KPI catalog

> **Status:** v1.0 (C03-T08). SQL: base measures in `sql/05_facts.sql`; KPI formulas in the `kpis()` macro of `sql/06_kpi_views.sql`, applied to every `vw_kpi_*` view. Final catalog with real values: C03-T13.
> Rule: every KPI is defined **once**, here, and computed in DuckDB. Google Sheets and Looker Studio only re-aggregate the published numerators and denominators as `SUM(numerator) / SUM(denominator)`.

## 1. Grain and attribution

**Grain of the fact table:** one row per `employee_id + date` for every day with any activity (logged time, a contact, a CSAT response or a QA evaluation). Days without activity have no row. A KPI is `NULL` when its denominator is 0.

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

| Column | Definition | Source |
|---|---|---|
| `logged_sec` | Seconds in any state except *Offline* | S3 |
| `productive_sec` | Seconds in *Available*, *On Call*, *After Call Work* or *Digital* (state catalog) | S3 |
| `calls_handled` | Calls with `talk_sec > 0`, inbound and outbound | S4 |
| `call_handle_sec` | `talk_sec + hold_sec + acw_sec` of handled calls | S4 |
| `tickets_touched` | Distinct tickets with ≥ 1 public reply by the agent that day | S5 |
| `ticket_replies` | Public replies | S5 |
| `tickets_solved` | `solved` events | S5 |
| `contacts` | `calls_handled + tickets_touched` | derived |
| `interactions` | `calls_handled + ticket_replies` | derived |
| `csat_responses` | Survey responses | S6 |
| `csat_satisfied` | Responses with score 4 or 5 | S6 |
| `qa_evaluations` | QA evaluations | S7 |
| `qa_score_sum` | Sum of QA scores (0–100) | S7 |
| `qa_critical_fails` | Evaluations with `critical_fail = true` | S7 |

## 3. KPIs

| KPI | Definition | Numerator | Denominator | Unit | Better | Answers |
|---|---|---|---|---|---|---|
| CPH — contacts per hour | Contacts handled per productive hour | `contacts` | `productive_sec / 3600` | contacts/h | Higher | BQ1, BQ2, BQ4 |
| IPH — interactions per hour | Interactions per productive hour | `interactions` | `productive_sec / 3600` | interactions/h | Higher | BQ1 |
| IPC — interactions per contact | Average interactions needed per contact | `interactions` | `contacts` | ratio | Lower | BQ1 |
| AHT — average handle time (voice) | Call-weighted average handle time | `call_handle_sec` | `calls_handled` | seconds | Lower | BQ2, BQ3, BQ4 |
| CSAT % | Share of satisfied survey responses | `csat_satisfied` | `csat_responses` | % | Higher | BQ2, BQ3 |
| QA score | Evaluation-weighted average QA score | `qa_score_sum` | `qa_evaluations` | points | Higher | BQ2, BQ3 |
| QA critical fail rate | Share of evaluations with a critical fail | `qa_critical_fails` | `qa_evaluations` | % | Lower | BQ2 |
| Productive Time % | Share of logged time spent in productive states | `productive_sec` | `logged_sec` | % | Higher | BQ1 |

## 4. Aggregation rule (sum / sum)

Any KPI over a week, month, team or site is `SUM(numerator) / SUM(denominator)` over the agent-day rows in scope. Averaging daily or per-agent KPIs is **not** allowed.

Example (shape only; real values in C03-T13): an agent with 2 calls at 300 s on Monday and 40 calls at 600 s on Tuesday.

| Method | AHT |
|---|---|
| Average of daily AHT `(300 + 600) / 2` | 450 s |
| Sum / sum `(2·300 + 40·600) / 42` | 586 s ✔ |

## 5. Data quality measures (published separately)

Not KPIs of agents; they answer BQ5 and travel in the data quality output, not in the agent-day table.

| Measure | Definition |
|---|---|
| Unresolved rows / interactions | Rows whose agent identifier could not be resolved, per source and day |
| Duplicate rows removed | Rows dropped by deduplication on the source key, per source and file |
| Coverage gaps | Days with no file for a daily source |
| Unknown state seconds | Seconds in state codes missing from the state catalog |
| Name cross-check mismatches | CSAT rows attributed by contact whose typed name is not a name alias of that agent (checked without validity dates, so a response after the agent's termination still matches) |
| CSAT name fallbacks | CSAT rows attributed by the survey's agent name because the contact was not found |
