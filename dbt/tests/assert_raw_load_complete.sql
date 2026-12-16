-- Every raw file was loaded in full: rows in the database = rows read from the file.
select *
from {{ ref('audit_raw_load') }}
where rows_in_db <> rows_loaded
