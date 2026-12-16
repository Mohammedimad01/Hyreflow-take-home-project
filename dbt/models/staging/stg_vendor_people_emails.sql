-- Grain: one row per (vendor record, email) (raw/people/vendor_people.jsonl).
-- P33: 471 vendor records carry two emails (work + personal). Every email is a match key.
select
    v.line::jsonb ->> 'id' as vendor_id,
    lower(trim(e.email)) as email,
    e.position::integer as email_position,
    split_part(lower(trim(e.email)), '@', 2) as email_domain,
    split_part(lower(trim(e.email)), '@', 2) in (
        {%- for d in var('personal_email_domains') %}'{{ d }}'{% if not loop.last %}, {% endif %}{% endfor -%}
    ) as is_personal_email
from {{ source('raw', 'vendor_people') }} as v
cross join lateral jsonb_array_elements_text(v.line::jsonb -> 'emails') with ordinality as e (email, position)
