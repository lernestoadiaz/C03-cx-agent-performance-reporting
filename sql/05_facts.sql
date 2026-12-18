-- One row per employee_id + local date with any activity; base measures only (kpi_catalog.md §2).
CREATE OR REPLACE TABLE fct_agent_day AS
WITH st AS (
    SELECT employee_id, local_date,
           CAST(sum(duration_sec) FILTER (WHERE is_logged) AS BIGINT)     AS logged_sec,
           CAST(sum(duration_sec) FILTER (WHERE is_productive) AS BIGINT) AS productive_sec
    FROM int_states WHERE employee_id IS NOT NULL GROUP BY ALL
), ca AS (
    SELECT employee_id, local_date,
           count(*) FILTER (WHERE talk_sec > 0) AS calls_handled,
           CAST(sum(talk_sec + hold_sec + acw_sec) FILTER (WHERE talk_sec > 0) AS BIGINT) AS call_handle_sec
    FROM int_calls WHERE employee_id IS NOT NULL GROUP BY ALL
), tk AS (
    SELECT employee_id, local_date,
           count(DISTINCT ticket_id) FILTER (WHERE event_type = 'public_reply') AS tickets_touched,
           count(*) FILTER (WHERE event_type = 'public_reply')                  AS ticket_replies,
           count(*) FILTER (WHERE event_type = 'solved')                        AS tickets_solved
    FROM int_ticket_events WHERE employee_id IS NOT NULL GROUP BY ALL
    HAVING ticket_replies + tickets_solved > 0          -- a customer `reopened` alone is not agent activity
), cs AS (
    SELECT employee_id, local_date, count(*) AS csat_responses, count(*) FILTER (WHERE satisfied) AS csat_satisfied
    FROM int_csat WHERE employee_id IS NOT NULL GROUP BY ALL
), qa AS (
    SELECT employee_id, local_date, count(*) AS qa_evaluations, CAST(sum(score) AS BIGINT) AS qa_score_sum,
           count(*) FILTER (WHERE critical_fail) AS qa_critical_fails
    FROM int_qa WHERE employee_id IS NOT NULL GROUP BY ALL
), keys AS (
    SELECT employee_id, local_date FROM st UNION SELECT employee_id, local_date FROM ca
    UNION SELECT employee_id, local_date FROM tk UNION SELECT employee_id, local_date FROM cs
    UNION SELECT employee_id, local_date FROM qa
), measures AS (
    SELECT k.employee_id, k.local_date,
           coalesce(st.logged_sec, 0)      AS logged_sec,
           coalesce(st.productive_sec, 0)  AS productive_sec,
           coalesce(ca.calls_handled, 0)   AS calls_handled,
           coalesce(ca.call_handle_sec, 0) AS call_handle_sec,
           coalesce(tk.tickets_touched, 0) AS tickets_touched,
           coalesce(tk.ticket_replies, 0)  AS ticket_replies,
           coalesce(tk.tickets_solved, 0)  AS tickets_solved,
           coalesce(cs.csat_responses, 0)  AS csat_responses,
           coalesce(cs.csat_satisfied, 0)  AS csat_satisfied,
           coalesce(qa.qa_evaluations, 0)  AS qa_evaluations,
           coalesce(qa.qa_score_sum, 0)    AS qa_score_sum,
           coalesce(qa.qa_critical_fails, 0) AS qa_critical_fails
    FROM keys k
    LEFT JOIN st ON st.employee_id = k.employee_id AND st.local_date = k.local_date
    LEFT JOIN ca ON ca.employee_id = k.employee_id AND ca.local_date = k.local_date
    LEFT JOIN tk ON tk.employee_id = k.employee_id AND tk.local_date = k.local_date
    LEFT JOIN cs ON cs.employee_id = k.employee_id AND cs.local_date = k.local_date
    LEFT JOIN qa ON qa.employee_id = k.employee_id AND qa.local_date = k.local_date
)
SELECT m.local_date AS date,
       m.employee_id,
       e.display_name AS agent_name,
       e.site,
       th.team,
       th.supervisor,
       e.skill,
       CAST(m.local_date - e.hire_date AS INTEGER) AS tenure_days,
       CAST(date_trunc('week', m.local_date) AS DATE) AS week_start,
       strftime(m.local_date, '%Y-%m') AS month,
       m.logged_sec, m.productive_sec,
       m.calls_handled, m.call_handle_sec,
       m.tickets_touched, m.ticket_replies, m.tickets_solved,
       m.calls_handled + m.tickets_touched AS contacts,
       m.calls_handled + m.ticket_replies  AS interactions,
       m.csat_responses, m.csat_satisfied,
       m.qa_evaluations, m.qa_score_sum, m.qa_critical_fails
FROM measures m
JOIN dim_employee e USING (employee_id)
-- Team valid on the date; after a termination (a late CSAT response) the last team the agent had.
ASOF LEFT JOIN dim_team_history th
  ON th.employee_id = m.employee_id AND m.local_date >= th.valid_from
WHERE m.local_date BETWEEN DATE '${START}' AND DATE '${END}'
ORDER BY date, employee_id;
