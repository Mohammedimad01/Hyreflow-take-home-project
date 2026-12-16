-- Grain: one row per (record, strong identifier). Strong identifiers are the two values
-- that identify one person: an email address, or a LinkedIn profile slug.
-- Vendor records contribute every email they carry (P33); scraped profiles have no email
-- and CRM contacts have no LinkedIn, so CRM and scraped can only meet through a vendor
-- record or through the guarded name + company fallback.
select 'vendor:' || vendor_id as record_key, 'email' as id_type, email as id_value, is_personal_email
from {{ ref('stg_vendor_people_emails') }}

union all

select 'crm:' || crm_id, 'email', email, is_personal_email
from {{ ref('stg_crm_contacts') }}

union all

select 'vendor:' || vendor_id, 'linkedin', linkedin_slug, false
from {{ ref('stg_vendor_people') }}
where linkedin_slug is not null

union all

select 'scraped:' || scraped_id, 'linkedin', linkedin_slug, false
from {{ ref('stg_scraped_profiles') }}
