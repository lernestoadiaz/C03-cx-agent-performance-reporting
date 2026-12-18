-- Staging: one table per source. Column names normalized on read (X10), types cast,
-- source file kept, totals rows flagged (X4). No joins, no deduplication.

CREATE OR REPLACE TABLE stg_roster AS
SELECT trim(employee_id)                    AS employee_id,
       trim(first_name)                     AS first_name,
       trim(last_name)                      AS last_name,
       trim(site)                           AS site,
       CAST(hire_date AS DATE)              AS hire_date,
       CAST(NULLIF(trim(termination_date), '') AS DATE) AS termination_date,
       lower(trim(phone_login))             AS phone_login,
       lower(trim(agent_email))             AS agent_email,
       trim(display_name)                   AS display_name,
       lower(trim(skill))                   AS skill
FROM read_csv('${RAW}-roster/*.csv', normalize_names = true, all_varchar = true);

CREATE OR REPLACE TABLE stg_team_history AS
SELECT trim(employee_id)                    AS employee_id,
       trim(team)                           AS team,
       trim(supervisor)                     AS supervisor,
       CAST(valid_from AS DATE)             AS valid_from,
       CAST(NULLIF(trim(valid_to), '') AS DATE) AS valid_to
FROM read_csv('${RAW}-team-history/*.csv', normalize_names = true, all_varchar = true);

CREATE OR REPLACE TABLE stg_agent_states AS
SELECT lower(trim(agent_login))             AS phone_login,
       trim(state)                          AS state,
       CAST(start_time_utc || '+00' AS TIMESTAMPTZ) AS start_utc,
       CAST(end_time_utc || '+00' AS TIMESTAMPTZ)   AS end_utc,
       hms_to_sec(duration)                 AS duration_sec,
       base_name(filename)                  AS source_file,
       coalesce(trim(agent_login), '') = '' AS is_total
FROM read_csv('${RAW}-agent-states/*.csv', normalize_names = true, all_varchar = true, filename = true);

CREATE OR REPLACE TABLE stg_calls AS
SELECT trim(call_id)                        AS call_id,
       lower(trim(agent_login))             AS phone_login,
       lower(trim(direction))               AS direction,
       CAST(start_utc AS TIMESTAMPTZ)       AS start_utc,
       CAST(talk_sec AS BIGINT)             AS talk_sec,
       CAST(hold_sec AS BIGINT)             AS hold_sec,
       CAST(acw_sec AS BIGINT)              AS acw_sec,
       trim(disposition)                    AS disposition,
       base_name(filename)                  AS source_file,
       coalesce(trim(agent_login), '') = '' AS is_total
FROM read_csv('${RAW}-calls/*.csv', normalize_names = true, all_varchar = true, filename = true);

CREATE OR REPLACE TABLE stg_ticket_events AS
SELECT trim(event_id)                       AS event_id,
       trim(ticket_id)                      AS ticket_id,
       lower(trim(channel))                 AS channel,
       lower(trim(agent_email))             AS agent_email,
       CAST(event_time AS TIMESTAMPTZ)      AS event_time,
       lower(trim(event_type))              AS event_type,
       base_name(filename)                  AS source_file
FROM read_csv('${RAW}-ticket-events/*.csv', normalize_names = true, all_varchar = true, filename = true);

CREATE OR REPLACE TABLE stg_csat AS
SELECT trim(survey_id)                      AS survey_id,
       lower(trim(contact_type))            AS contact_type,
       trim(contact_id)                     AS contact_id,
       trim(agent_name)                     AS agent_name,
       CAST(responded_at AS TIMESTAMP)      AS responded_local,   -- agent's local time, no offset (X3)
       CAST(score AS INTEGER)               AS score,
       base_name(filename)                  AS source_file
FROM read_csv('${RAW}-csat/*.csv', normalize_names = true, all_varchar = true, filename = true);

CREATE OR REPLACE TABLE stg_qa AS
SELECT trim(evaluation_id)                  AS evaluation_id,
       trim(evaluated_agent)                AS evaluated_agent,
       trim(evaluator)                      AS evaluator,
       CAST(evaluation_date AS DATE)        AS evaluation_date,
       lower(trim(contact_type))            AS contact_type,
       trim(contact_id)                     AS contact_id,
       CAST(score AS INTEGER)               AS score,
       upper(trim(critical_fail)) = 'Y'     AS critical_fail,
       base_name(filename)                  AS source_file
FROM read_csv('${RAW}-qa/*.csv', normalize_names = true, all_varchar = true, filename = true);
