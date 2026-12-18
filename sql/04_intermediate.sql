-- Resolved events: deduplicated on the source key (keep the earliest file), agent resolved by validity,
-- local date of the agent's site. Unresolved rows keep employee_id NULL and are dated on the helpdesk calendar.
-- A match to more than one employee is treated as unresolved (never guessed).

CREATE OR REPLACE TABLE int_states AS
WITH base AS (
    SELECT * FROM stg_agent_states WHERE NOT is_total
    QUALIFY row_number() OVER (PARTITION BY phone_login, start_utc, state ORDER BY source_file) = 1
), res AS (
    SELECT b.phone_login, b.start_utc, b.state, a.employee_id, a.tz
    FROM base b JOIN dim_alias a
      ON a.platform = 'phone' AND a.alias_norm = b.phone_login
     AND b.start_utc >= a.valid_from_utc AND b.start_utc < a.valid_to_utc
    QUALIFY count(*) OVER (PARTITION BY b.phone_login, b.start_utc, b.state) = 1
)
SELECT b.phone_login, b.state, b.start_utc, b.end_utc, b.duration_sec, b.source_file,
       r.employee_id,
       CAST(timezone(coalesce(r.tz, '${HELPDESK_TZ}'), b.start_utc) AS DATE) AS local_date,
       coalesce(c.is_logged, true)       AS is_logged,      -- unknown codes: logged, not productive (X7)
       coalesce(c.is_productive, false)  AS is_productive,
       c.state IS NULL                   AS is_unknown_state
FROM base b
LEFT JOIN res r USING (phone_login, start_utc, state)
LEFT JOIN ref_state_catalog c ON c.state = b.state;

CREATE OR REPLACE TABLE int_calls AS
WITH base AS (
    SELECT * FROM stg_calls WHERE NOT is_total
    QUALIFY row_number() OVER (PARTITION BY call_id ORDER BY source_file) = 1   -- X5
), res AS (
    SELECT b.call_id, a.employee_id, a.tz
    FROM base b JOIN dim_alias a
      ON a.platform = 'phone' AND a.alias_norm = b.phone_login
     AND b.start_utc >= a.valid_from_utc AND b.start_utc < a.valid_to_utc   -- X8
    QUALIFY count(*) OVER (PARTITION BY b.call_id) = 1
)
SELECT b.* EXCLUDE (is_total), r.employee_id,
       CAST(timezone(coalesce(r.tz, '${HELPDESK_TZ}'), b.start_utc) AS DATE) AS local_date
FROM base b LEFT JOIN res r USING (call_id);

CREATE OR REPLACE TABLE int_ticket_events AS
WITH base AS (
    SELECT * FROM stg_ticket_events
    QUALIFY row_number() OVER (PARTITION BY event_id ORDER BY source_file) = 1
), res AS (
    SELECT b.event_id, a.employee_id, a.tz
    FROM base b JOIN dim_alias a
      ON a.platform = 'email' AND a.alias_norm = b.agent_email
     AND b.event_time >= a.valid_from_utc AND b.event_time < a.valid_to_utc
    QUALIFY count(*) OVER (PARTITION BY b.event_id) = 1
)
SELECT b.*, r.employee_id,
       CAST(timezone(coalesce(r.tz, '${HELPDESK_TZ}'), b.event_time) AS DATE) AS local_date,
       timezone(coalesce(r.tz, '${HELPDESK_TZ}'), b.event_time) AS event_local
FROM base b LEFT JOIN res r USING (event_id);

-- CSAT (kpi_catalog.md §1): agent of the surveyed contact; for tickets, the agent of the last `solved`
-- before the response. If the contact is not found, the typed name is the fallback. Dated on the response.
CREATE OR REPLACE TABLE int_csat AS
WITH base AS (
    SELECT * FROM stg_csat
    QUALIFY row_number() OVER (PARTITION BY survey_id ORDER BY source_file) = 1
), by_call AS (
    SELECT b.survey_id, c.employee_id
    FROM base b JOIN int_calls c ON b.contact_type = 'call' AND c.call_id = b.contact_id
    WHERE c.employee_id IS NOT NULL
), by_ticket AS (
    SELECT b.survey_id, arg_max(t.employee_id, t.event_time) AS employee_id
    FROM base b JOIN int_ticket_events t
      ON b.contact_type = 'ticket' AND t.ticket_id = b.contact_id AND t.event_type = 'solved'
     AND t.employee_id IS NOT NULL AND t.event_local <= b.responded_local
    GROUP BY b.survey_id
), by_contact AS (
    SELECT * FROM by_call UNION ALL SELECT * FROM by_ticket
), by_name AS (
    SELECT b.survey_id, a.employee_id
    FROM base b JOIN dim_alias a
      ON a.platform = 'name' AND a.alias_norm = name_norm(b.agent_name)
     AND CAST(b.responded_local AS DATE) BETWEEN a.valid_from AND a.valid_to
    QUALIFY count(*) OVER (PARTITION BY b.survey_id) = 1
)
SELECT b.*,
       coalesce(c.employee_id, n.employee_id) AS employee_id,
       CASE WHEN c.employee_id IS NOT NULL THEN 'contact'
            WHEN n.employee_id IS NOT NULL THEN 'name_fallback'
            ELSE 'unresolved' END AS attribution,
       -- Cross-check: does the typed name belong to the contact's agent? No validity here: a response can
       -- arrive after the agent's termination and still carry the right name.
       CASE WHEN c.employee_id IS NOT NULL THEN EXISTS (
           SELECT 1 FROM dim_alias x
           WHERE x.platform = 'name' AND x.employee_id = c.employee_id AND x.alias_norm = name_norm(b.agent_name))
       END AS name_matches,
       CAST(b.responded_local AS DATE) AS local_date,
       b.score >= 4 AS satisfied
FROM base b
LEFT JOIN by_contact c USING (survey_id)
LEFT JOIN by_name n USING (survey_id);

CREATE OR REPLACE TABLE int_qa AS
WITH base AS (
    SELECT * FROM stg_qa
    QUALIFY row_number() OVER (PARTITION BY evaluation_id ORDER BY source_file) = 1
), res AS (
    SELECT b.evaluation_id, a.employee_id
    FROM base b JOIN dim_alias a
      ON a.platform = 'name' AND a.alias_norm = name_norm(b.evaluated_agent)
     AND b.evaluation_date BETWEEN a.valid_from AND a.valid_to
    QUALIFY count(*) OVER (PARTITION BY b.evaluation_id) = 1
)
SELECT b.*, r.employee_id, b.evaluation_date AS local_date
FROM base b LEFT JOIN res r USING (evaluation_id);
