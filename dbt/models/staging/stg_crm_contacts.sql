-- Grain: one row per CRM contact (raw/people/crm_contacts.csv).
with src as (
    select
        id as crm_id,
        -- P41: 61 rows have an empty first_name and 'LAST, First' in last_name
        case
            when trim(first_name) = '' and last_name like '%,%'
                then initcap(trim(split_part(last_name, ',', 2)))
            else nullif(trim(first_name), '')
        end as first_name,
        case
            when trim(first_name) = '' and last_name like '%,%'
                then initcap(trim(split_part(last_name, ',', 1)))
            else nullif(trim(last_name), '')
        end as last_name,
        -- P37: upper case and trailing whitespace
        nullif(lower(trim(email)), '') as email,
        phone as phone_raw,
        {{ clean_text('company') }} as company,  -- P40
        {{ clean_text('title') }} as title_clean,  -- P40
        title as title_raw,
        city as city_raw,
        {{ to_utc('created_at') }} as created_at,
        {{ to_utc('updated_at') }} as updated_at
    from {{ source('raw', 'crm_contacts') }}
)

select
    s.crm_id,
    s.first_name,
    s.last_name,
    concat_ws(' ', s.first_name, s.last_name) as full_name,
    {{ name_key("concat_ws(' ', s.first_name, s.last_name)") }} as name_key,
    s.email,
    split_part(s.email, '@', 2) as email_domain,
    split_part(s.email, '@', 2) in (
        {%- for d in var('personal_email_domains') %}'{{ d }}'{% if not loop.last %}, {% endif %}{% endfor -%}
    ) as is_personal_email,
    -- P38: placeholders (n/a, N/A, null, -, blank) -> null; P39: 4 formats -> E.164
    case when {{ clean_text('s.phone_raw') }} is not null then {{ phone_e164('s.phone_raw') }} end as phone,
    s.phone_raw,
    s.company,
    t.title,  -- P44
    s.title_raw,
    c.city,   -- P40 placeholders, P42 variants
    s.city_raw,
    s.created_at,
    s.updated_at
from src as s
left join {{ ref('title_aliases') }} as t on t.title_raw = s.title_clean
left join {{ ref('city_aliases') }} as c on c.city_key = {{ city_key('s.city_raw') }}
