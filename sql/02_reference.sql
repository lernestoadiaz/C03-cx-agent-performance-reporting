-- Reference tables: state catalog (X7), site time zones, manual alias overrides.
CREATE OR REPLACE TABLE ref_state_catalog AS
SELECT state, CAST(is_logged AS BOOLEAN) AS is_logged, CAST(is_productive AS BOOLEAN) AS is_productive, description
FROM read_csv('${SQL_DIR}/ref_state_catalog.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE ref_site_tz AS
SELECT * FROM (VALUES ('North', 'America/Mexico_City'), ('South', 'America/Bogota')) AS t(site, tz);

-- Known spelling variants mapped by hand; every entry is listed in data_quality.md.
CREATE OR REPLACE TABLE ref_alias_overrides AS
SELECT * FROM read_csv('${SQL_DIR}/ref_alias_overrides.csv', header = true,
    columns = {'platform': 'VARCHAR', 'alias': 'VARCHAR', 'employee_id': 'VARCHAR', 'note': 'VARCHAR'});
