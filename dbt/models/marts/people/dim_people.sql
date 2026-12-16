-- Grain: one row per unique person across vendor, CRM and scraped records.
--
-- Survivorship: which source wins for each field, and why (docs/DECISIONS.md D31).
--   name           CRM > vendor > scraped. CRM splits first/last and is typed by recruiters.
--                  All records of a person share the same name_key, so this only picks
--                  the display form.
--   linkedin       the person's single slug (a test proves no person has two). Present
--                  in vendor and scraped; identical wherever both exist.
--   title, company taken TOGETHER from the most recently observed record that has a
--                  company (most recent overall if none does). People change jobs: for 65
--                  slugs vendor and scraped disagree on company, and each record's work
--                  email matches its own company, so the newer record is the current job.
--                  Ties: scraped > vendor > crm (public profile is self-maintained).
--   primary email  1. a work email at the current company; 2. else the personal email;
--                  3. else the most recent work email at a former employer. An old
--                  employer's address will bounce, so a personal address beats it.
--   personal email most recently observed personal address (gmail), if any.
--   city           most recently observed non-null city (all records of a person agree).
--   phone          CRM only (no other source has phones); most recent CRM record.
with
records as (
    select r.*, c.person_id,
           case r.source when 'scraped' then 1 when 'vendor' then 2 else 3 end as recency_tiebreak,
           case r.source when 'crm' then 1 when 'vendor' then 2 else 3 end as name_priority
    from {{ ref('int_people__records') }} as r
    join {{ ref('int_people__clusters') }} as c using (record_key)
),

name_pick as (
    select distinct on (person_id) person_id, full_name, first_name, last_name, name_key
    from records
    order by person_id, name_priority, record_key
),

job_pick as (
    select distinct on (person_id) person_id, title, company, source as job_source, observed_at as job_observed_at
    from records
    where title is not null or company is not null
    order by person_id, (company is not null) desc, observed_at desc, recency_tiebreak, record_key
),

emails as (
    select
        c.person_id,
        i.id_value as email,
        i.is_personal_email,
        max(r.observed_at) as observed_at
    from {{ ref('int_people__identifiers') }} as i
    join {{ ref('int_people__clusters') }} as c using (record_key)
    join records as r using (record_key)
    where i.id_type = 'email'
    group by 1, 2, 3
),

primary_email as (
    select distinct on (e.person_id) e.person_id, e.email
    from emails as e
    left join job_pick as j using (person_id)
    order by e.person_id,
             case
                 when not e.is_personal_email
                      and split_part(split_part(e.email, '@', 2), '.', 1) = lower(j.company) then 1  -- work, current company
                 when e.is_personal_email then 2                                                   -- personal
                 else 3                                                                            -- work, former employer
             end,
             e.observed_at desc,
             e.email
),

personal_email as (
    select distinct on (person_id) person_id, email
    from emails
    where is_personal_email
    order by person_id, observed_at desc, email
),

slug as (
    select person_id, min(linkedin_slug) as linkedin_slug
    from records
    group by person_id
),

city_pick as (
    select distinct on (person_id) person_id, city
    from records
    where city is not null
    order by person_id, observed_at desc, recency_tiebreak, record_key
),

phone_pick as (
    select distinct on (person_id) person_id, phone
    from records
    where phone is not null
    order by person_id, observed_at desc, record_key
),

coverage as (
    select
        person_id,
        count(*) as source_records,
        count(*) filter (where source = 'vendor') as vendor_records,
        count(*) filter (where source = 'crm') as crm_records,
        count(*) filter (where source = 'scraped') as scraped_records,
        max(observed_at) as last_observed_at
    from records
    group by person_id
),

basis as (
    select person_id, bool_or(match_basis = 'strong id + name/company link') as linked_by_name_company
    from {{ ref('int_people__clusters') }}
    group by person_id
)

select
    c.person_id,
    n.full_name,
    n.first_name,
    n.last_name,
    pe.email as primary_email,
    pp.email as personal_email,
    s.linkedin_slug,
    case when s.linkedin_slug is not null then 'https://www.linkedin.com/in/' || s.linkedin_slug end as linkedin_url,
    j.title,
    j.company,
    j.job_source,
    ci.city,
    ph.phone,
    c.source_records,
    c.vendor_records > 0 as in_vendor,
    c.crm_records > 0 as in_crm,
    c.scraped_records > 0 as in_scraped,
    c.vendor_records,
    c.crm_records,
    c.scraped_records,
    b.linked_by_name_company,
    c.last_observed_at
from coverage as c
join name_pick as n using (person_id)
join basis as b using (person_id)
left join job_pick as j using (person_id)
left join primary_email as pe using (person_id)
left join personal_email as pp using (person_id)
left join slug as s using (person_id)
left join city_pick as ci using (person_id)
left join phone_pick as ph using (person_id)
order by c.person_id
