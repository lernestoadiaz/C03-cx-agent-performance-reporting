-- Identity: employees, aliases with validity, team history (data_model.md §3).
CREATE OR REPLACE TABLE dim_employee AS
SELECT r.*, s.tz, name_norm(r.display_name) AS name_norm
FROM stg_roster r JOIN ref_site_tz s USING (site);

CREATE OR REPLACE TABLE dim_team_history AS
SELECT employee_id, team, supervisor, valid_from, coalesce(valid_to, DATE '9999-12-31') AS valid_to
FROM stg_team_history;

-- An alias is valid from the hire date to the termination date (inclusive), in the employee's local time.
-- valid_*_utc bound the same range as instants, so timestamped events resolve without knowing the site first.
CREATE OR REPLACE TABLE dim_alias AS
WITH aliases AS (
    SELECT 'phone' AS platform, phone_login AS alias_norm, employee_id FROM dim_employee
    UNION ALL SELECT 'email', agent_email, employee_id FROM dim_employee
    UNION ALL SELECT 'name', name_norm, employee_id FROM dim_employee
    UNION ALL
    SELECT platform, CASE WHEN platform = 'name' THEN name_norm(alias) ELSE lower(trim(alias)) END, employee_id
    FROM ref_alias_overrides
)
SELECT a.platform, a.alias_norm, a.employee_id, e.tz,
       e.hire_date AS valid_from,
       coalesce(e.termination_date, DATE '9999-12-31') AS valid_to,
       timezone(e.tz, CAST(e.hire_date AS TIMESTAMP)) AS valid_from_utc,
       timezone(e.tz, CAST(coalesce(e.termination_date, DATE '9999-12-30') + 1 AS TIMESTAMP)) AS valid_to_utc  -- exclusive
FROM aliases a JOIN dim_employee e USING (employee_id);
