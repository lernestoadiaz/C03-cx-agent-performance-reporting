-- Helpers shared by every layer.
CREATE OR REPLACE MACRO safe_div(n, d) AS CASE WHEN d IS NULL OR d = 0 THEN NULL ELSE n::DOUBLE / d END;

-- "Last, First" -> "first last"; accents removed; spaces collapsed; lower case (data_model.md §3).
CREATE OR REPLACE MACRO name_norm(s) AS lower(strip_accents(regexp_replace(trim(
    CASE WHEN contains(s, ',') THEN trim(split_part(s, ',', 2)) || ' ' || trim(split_part(s, ',', 1)) ELSE s END
), '\s+', ' ', 'g')));

CREATE OR REPLACE MACRO hms_to_sec(s) AS
    split_part(s, ':', 1)::BIGINT * 3600 + split_part(s, ':', 2)::BIGINT * 60 + split_part(s, ':', 3)::BIGINT;

CREATE OR REPLACE MACRO base_name(f) AS regexp_extract(replace(f, '\', '/'), '[^/]+$');
CREATE OR REPLACE MACRO file_date(f) AS TRY_CAST(regexp_extract(f, '(\d{4}-\d{2}-\d{2})', 1) AS DATE);
