-- Grain: one row per source record (every vendor, CRM and scraped record exactly once).
-- Required by the brief: (source, record_id, person_id), source in vendor | crm | scraped.
select
    source,
    record_id,
    person_id
from {{ ref('int_people__clusters') }}
order by source, record_id
