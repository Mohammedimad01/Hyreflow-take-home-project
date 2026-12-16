-- The brief: person_source_map maps EVERY source record to exactly one person.
-- Fails for any vendor / CRM / scraped record that is missing or appears more than once.
with expected as (
    select 'vendor' as source, vendor_id as record_id from {{ ref('stg_vendor_people') }}
    union all select 'crm', crm_id from {{ ref('stg_crm_contacts') }}
    union all select 'scraped', scraped_id from {{ ref('stg_scraped_profiles') }}
),

mapped as (
    select source, record_id, count(*) as times_mapped
    from {{ ref('person_source_map') }}
    group by 1, 2
)

select coalesce(e.source, m.source) as source, coalesce(e.record_id, m.record_id) as record_id,
       coalesce(m.times_mapped, 0) as times_mapped
from expected as e
full join mapped as m using (source, record_id)
where m.times_mapped is distinct from 1 or e.record_id is null
