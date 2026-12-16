-- Grain: one row per vendor record (raw/people/vendor_people.jsonl).
-- Emails are a list (P33): see stg_vendor_people_emails for one row per email.
with src as (
    select line::jsonb as j from {{ source('raw', 'vendor_people') }}
),

fields as (
    select
        j ->> 'id' as vendor_id,
        regexp_replace(trim(j ->> 'full_name'), '\s+', ' ', 'g') as full_name,
        j -> 'job' ->> 'title' as title_raw,
        {{ clean_text("j -> 'job' ->> 'company'") }} as company,
        j ->> 'location' as city_raw,        -- P36: null for 239 records
        j ->> 'linkedin_url' as linkedin_url, -- P36: null for 143 records
        {{ to_utc("j ->> 'updated_at'") }} as updated_at,
        j -> 'emails' as emails
    from src
)

select
    f.vendor_id,
    f.full_name,
    {{ name_key('f.full_name') }} as name_key,
    -- P44: abbreviations (PM, EM, AE, ...) -> full title via the title_aliases seed
    t.title,
    f.title_raw,
    f.company,
    -- P42: city variants -> canonical city via the city_aliases seed
    c.city,
    f.city_raw,
    f.linkedin_url,
    -- P35: 3 URL shapes + upper-case slugs -> one lower-case slug
    {{ linkedin_slug('f.linkedin_url') }} as linkedin_slug,
    lower(trim(f.emails ->> 0)) as primary_email,
    jsonb_array_length(f.emails) as email_count,
    f.updated_at
from fields as f
left join {{ ref('title_aliases') }} as t on t.title_raw = {{ clean_text('f.title_raw') }}
left join {{ ref('city_aliases') }} as c on c.city_key = {{ city_key('f.city_raw') }}
