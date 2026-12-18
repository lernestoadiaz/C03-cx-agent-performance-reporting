-- Data quality summary (kpi_catalog.md §5): one row per source x check x date (date NULL = whole period).
CREATE OR REPLACE TABLE dq_summary AS
WITH period AS (
    SELECT CAST(d AS DATE) AS d FROM generate_series(DATE '${START}', DATE '${END}', INTERVAL 1 DAY) g(d)
), totals AS (
    SELECT 'agent-states' AS source, 'totals_rows_dropped' AS check_name, CAST(NULL AS DATE) AS date,
           count(*) AS value, NULL AS detail FROM stg_agent_states WHERE is_total
    UNION ALL
    SELECT 'calls', 'totals_rows_dropped', NULL, count(*), NULL FROM stg_calls WHERE is_total
), duplicates AS (
    SELECT 'calls' AS source, 'duplicate_rows_removed' AS check_name, file_date(source_file) AS date,
           count(*) AS value, source_file AS detail
    FROM (SELECT source_file, row_number() OVER (PARTITION BY call_id ORDER BY source_file) AS rn
          FROM stg_calls WHERE NOT is_total) WHERE rn > 1 GROUP BY source_file
    UNION ALL
    SELECT 'agent-states', 'duplicate_rows_removed', NULL, count(*) - (SELECT count(*) FROM int_states), NULL
    FROM stg_agent_states WHERE NOT is_total
    UNION ALL
    SELECT 'ticket-events', 'duplicate_rows_removed', NULL, count(*) - (SELECT count(*) FROM int_ticket_events), NULL FROM stg_ticket_events
    UNION ALL
    SELECT 'csat', 'duplicate_rows_removed', NULL, count(*) - (SELECT count(*) FROM int_csat), NULL FROM stg_csat
    UNION ALL
    SELECT 'qa', 'duplicate_rows_removed', NULL, count(*) - (SELECT count(*) FROM int_qa), NULL FROM stg_qa
), files AS (
    SELECT DISTINCT 'agent-states' AS source, file_date(source_file) AS d FROM stg_agent_states
    UNION ALL SELECT DISTINCT 'calls', file_date(source_file) FROM stg_calls
    UNION ALL SELECT DISTINCT 'ticket-events', file_date(source_file) FROM stg_ticket_events
    UNION ALL SELECT DISTINCT 'csat', file_date(source_file) FROM stg_csat
), coverage AS (
    SELECT s.source, 'coverage_gap' AS check_name, p.d AS date, 1 AS value, 'no file for this date' AS detail
    FROM (SELECT DISTINCT source FROM files) s CROSS JOIN period p
    WHERE NOT EXISTS (SELECT 1 FROM files f WHERE f.source = s.source AND f.d = p.d)
), unresolved AS (
    SELECT 'agent-states' AS source, 'unresolved_rows' AS check_name, local_date AS date, count(*) AS value,
           'phone_login=' || phone_login AS detail
    FROM int_states WHERE employee_id IS NULL GROUP BY ALL
    UNION ALL SELECT 'calls', 'unresolved_rows', local_date, count(*), 'phone_login=' || phone_login
    FROM int_calls WHERE employee_id IS NULL GROUP BY ALL
    UNION ALL SELECT 'ticket-events', 'unresolved_rows', local_date, count(*), 'agent_email=' || agent_email
    FROM int_ticket_events WHERE employee_id IS NULL GROUP BY ALL
    UNION ALL SELECT 'csat', 'unresolved_rows', local_date, count(*), 'agent_name=' || agent_name
    FROM int_csat WHERE employee_id IS NULL GROUP BY ALL
    UNION ALL SELECT 'qa', 'unresolved_rows', local_date, count(*), 'evaluated_agent=' || evaluated_agent
    FROM int_qa WHERE employee_id IS NULL GROUP BY ALL
), unknown_states AS (
    SELECT 'agent-states' AS source, 'unknown_state_seconds' AS check_name, NULL AS date,
           CAST(sum(duration_sec) AS BIGINT) AS value, 'state=' || state AS detail
    FROM int_states WHERE is_unknown_state GROUP BY state
), csat_checks AS (
    SELECT 'csat' AS source, 'csat_name_fallback' AS check_name, local_date AS date, count(*) AS value,
           'contact not found; attributed by typed name' AS detail
    FROM int_csat WHERE attribution = 'name_fallback' GROUP BY ALL
    UNION ALL SELECT 'csat', 'csat_name_mismatch', NULL, count(*), 'typed name does not resolve to the contact agent'
    FROM int_csat WHERE name_matches = false
), resolution AS (
    SELECT source, 'resolved_share' AS check_name, NULL AS date, round(avg(resolved::INT), 6) AS value, NULL AS detail
    FROM (SELECT 'agent-states' AS source, employee_id IS NOT NULL AS resolved FROM int_states
          UNION ALL SELECT 'calls', employee_id IS NOT NULL FROM int_calls
          UNION ALL SELECT 'ticket-events', employee_id IS NOT NULL FROM int_ticket_events
          UNION ALL SELECT 'csat', employee_id IS NOT NULL FROM int_csat
          UNION ALL SELECT 'qa', employee_id IS NOT NULL FROM int_qa)
    GROUP BY source
)
SELECT source, check_name, date, CAST(value AS DOUBLE) AS value, detail FROM (
    SELECT * FROM totals UNION ALL SELECT * FROM duplicates UNION ALL SELECT * FROM coverage
    UNION ALL SELECT * FROM unresolved UNION ALL SELECT * FROM unknown_states
    UNION ALL SELECT * FROM csat_checks UNION ALL SELECT * FROM resolution)
WHERE value <> 0 OR check_name = 'resolved_share'
ORDER BY source, check_name, date NULLS FIRST, detail;
