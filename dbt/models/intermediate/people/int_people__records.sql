-- Grain: one row per source person record (vendor + crm + scraped = 4,966 rows).
-- The three sources on one shape, ready for matching and survivorship.
-- record_key = '<source>:<record_id>' is unique across sources.
select
    'vendor' as source,
    vendor_id as record_id,
    'vendor:' || vendor_id as record_key,
    full_name,
    null::text as first_name,
    null::text as last_name,
    name_key,
    title,
    company,
    lower(company) as company_key,
    city,
    null::text as phone,
    linkedin_slug,
    updated_at as observed_at  -- when this source last saw the person
from {{ ref('stg_vendor_people') }}

union all

select
    'crm', crm_id, 'crm:' || crm_id,
    full_name, first_name, last_name, name_key,
    title, company, lower(company), city, phone,
    null,  -- the CRM has no LinkedIn field
    updated_at
from {{ ref('stg_crm_contacts') }}

union all

select
    'scraped', scraped_id, 'scraped:' || scraped_id,
    full_name, null, null, name_key,
    title, company, lower(company), city, null,
    linkedin_slug,
    scraped_at
from {{ ref('stg_scraped_profiles') }}
