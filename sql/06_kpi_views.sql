-- KPI views (kpi_catalog.md §3). Every KPI is SUM(numerator) / SUM(denominator) at the view's grain;
-- no view averages daily or per-agent ratios (§4). The agent-week and team-week views are the reference
-- for the Sheets/Looker reconciliation tests.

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

CREATE OR REPLACE VIEW vw_kpi_agent_day AS SELECT * FROM kpis('fct_agent_day');

CREATE OR REPLACE VIEW agg_agent_week AS
SELECT employee_id, week_start,
       arg_max(agent_name, date) AS agent_name, arg_max(team, date) AS team, arg_max(skill, date) AS skill, min(tenure_days) AS tenure_days_start,
       CAST(sum(logged_sec) AS BIGINT) AS logged_sec,
       CAST(sum(productive_sec) AS BIGINT) AS productive_sec,
       CAST(sum(calls_handled) AS BIGINT) AS calls_handled,
       CAST(sum(call_handle_sec) AS BIGINT) AS call_handle_sec,
       CAST(sum(tickets_touched) AS BIGINT) AS tickets_touched,
       CAST(sum(ticket_replies) AS BIGINT) AS ticket_replies,
       CAST(sum(tickets_solved) AS BIGINT) AS tickets_solved,
       CAST(sum(contacts) AS BIGINT) AS contacts,
       CAST(sum(interactions) AS BIGINT) AS interactions,
       CAST(sum(csat_responses) AS BIGINT) AS csat_responses,
       CAST(sum(csat_satisfied) AS BIGINT) AS csat_satisfied,
       CAST(sum(qa_evaluations) AS BIGINT) AS qa_evaluations,
       CAST(sum(qa_score_sum) AS BIGINT) AS qa_score_sum,
       CAST(sum(qa_critical_fails) AS BIGINT) AS qa_critical_fails
FROM fct_agent_day
GROUP BY employee_id, week_start;
CREATE OR REPLACE VIEW vw_kpi_agent_week AS SELECT * FROM kpis('agg_agent_week');

CREATE OR REPLACE VIEW agg_agent_month AS
SELECT employee_id, month,
       arg_max(agent_name, date) AS agent_name, arg_max(team, date) AS team, arg_max(skill, date) AS skill,
       CAST(sum(logged_sec) AS BIGINT) AS logged_sec,
       CAST(sum(productive_sec) AS BIGINT) AS productive_sec,
       CAST(sum(calls_handled) AS BIGINT) AS calls_handled,
       CAST(sum(call_handle_sec) AS BIGINT) AS call_handle_sec,
       CAST(sum(tickets_touched) AS BIGINT) AS tickets_touched,
       CAST(sum(ticket_replies) AS BIGINT) AS ticket_replies,
       CAST(sum(tickets_solved) AS BIGINT) AS tickets_solved,
       CAST(sum(contacts) AS BIGINT) AS contacts,
       CAST(sum(interactions) AS BIGINT) AS interactions,
       CAST(sum(csat_responses) AS BIGINT) AS csat_responses,
       CAST(sum(csat_satisfied) AS BIGINT) AS csat_satisfied,
       CAST(sum(qa_evaluations) AS BIGINT) AS qa_evaluations,
       CAST(sum(qa_score_sum) AS BIGINT) AS qa_score_sum,
       CAST(sum(qa_critical_fails) AS BIGINT) AS qa_critical_fails
FROM fct_agent_day
GROUP BY employee_id, month;
CREATE OR REPLACE VIEW vw_kpi_agent_month AS SELECT * FROM kpis('agg_agent_month');

CREATE OR REPLACE VIEW agg_team_week AS
SELECT team, week_start,
       count(DISTINCT employee_id) AS agents,
       CAST(sum(logged_sec) AS BIGINT) AS logged_sec,
       CAST(sum(productive_sec) AS BIGINT) AS productive_sec,
       CAST(sum(calls_handled) AS BIGINT) AS calls_handled,
       CAST(sum(call_handle_sec) AS BIGINT) AS call_handle_sec,
       CAST(sum(tickets_touched) AS BIGINT) AS tickets_touched,
       CAST(sum(ticket_replies) AS BIGINT) AS ticket_replies,
       CAST(sum(tickets_solved) AS BIGINT) AS tickets_solved,
       CAST(sum(contacts) AS BIGINT) AS contacts,
       CAST(sum(interactions) AS BIGINT) AS interactions,
       CAST(sum(csat_responses) AS BIGINT) AS csat_responses,
       CAST(sum(csat_satisfied) AS BIGINT) AS csat_satisfied,
       CAST(sum(qa_evaluations) AS BIGINT) AS qa_evaluations,
       CAST(sum(qa_score_sum) AS BIGINT) AS qa_score_sum,
       CAST(sum(qa_critical_fails) AS BIGINT) AS qa_critical_fails
FROM fct_agent_day
GROUP BY team, week_start;
CREATE OR REPLACE VIEW vw_kpi_team_week AS SELECT * FROM kpis('agg_team_week');

CREATE OR REPLACE VIEW agg_team_month AS
SELECT team, month,
       count(DISTINCT employee_id) AS agents,
       CAST(sum(logged_sec) AS BIGINT) AS logged_sec,
       CAST(sum(productive_sec) AS BIGINT) AS productive_sec,
       CAST(sum(calls_handled) AS BIGINT) AS calls_handled,
       CAST(sum(call_handle_sec) AS BIGINT) AS call_handle_sec,
       CAST(sum(tickets_touched) AS BIGINT) AS tickets_touched,
       CAST(sum(ticket_replies) AS BIGINT) AS ticket_replies,
       CAST(sum(tickets_solved) AS BIGINT) AS tickets_solved,
       CAST(sum(contacts) AS BIGINT) AS contacts,
       CAST(sum(interactions) AS BIGINT) AS interactions,
       CAST(sum(csat_responses) AS BIGINT) AS csat_responses,
       CAST(sum(csat_satisfied) AS BIGINT) AS csat_satisfied,
       CAST(sum(qa_evaluations) AS BIGINT) AS qa_evaluations,
       CAST(sum(qa_score_sum) AS BIGINT) AS qa_score_sum,
       CAST(sum(qa_critical_fails) AS BIGINT) AS qa_critical_fails
FROM fct_agent_day
GROUP BY team, month;
CREATE OR REPLACE VIEW vw_kpi_team_month AS SELECT * FROM kpis('agg_team_month');

CREATE OR REPLACE VIEW agg_total AS
SELECT count(DISTINCT employee_id) AS agents,
       CAST(sum(logged_sec) AS BIGINT) AS logged_sec,
       CAST(sum(productive_sec) AS BIGINT) AS productive_sec,
       CAST(sum(calls_handled) AS BIGINT) AS calls_handled,
       CAST(sum(call_handle_sec) AS BIGINT) AS call_handle_sec,
       CAST(sum(tickets_touched) AS BIGINT) AS tickets_touched,
       CAST(sum(ticket_replies) AS BIGINT) AS ticket_replies,
       CAST(sum(tickets_solved) AS BIGINT) AS tickets_solved,
       CAST(sum(contacts) AS BIGINT) AS contacts,
       CAST(sum(interactions) AS BIGINT) AS interactions,
       CAST(sum(csat_responses) AS BIGINT) AS csat_responses,
       CAST(sum(csat_satisfied) AS BIGINT) AS csat_satisfied,
       CAST(sum(qa_evaluations) AS BIGINT) AS qa_evaluations,
       CAST(sum(qa_score_sum) AS BIGINT) AS qa_score_sum,
       CAST(sum(qa_critical_fails) AS BIGINT) AS qa_critical_fails
FROM fct_agent_day;
CREATE OR REPLACE VIEW vw_kpi_total AS SELECT * FROM kpis('agg_total');
