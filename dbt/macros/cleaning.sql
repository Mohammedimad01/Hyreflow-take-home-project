{#- Small, reusable cleaning rules. Each is referenced from the staging models
    with the DATA_PROBLEMS.md number it fixes. -#}

{#- Timestamp text -> timestamptz in UTC.
    Values with Z or an offset are converted using that offset; zone-less values
    ('2026-09-25 18:04:05', P05) are UTC per DATA.md. Never depends on the session time zone. -#}
{% macro to_utc(col) -%}
    case
        when nullif(trim({{ col }}), '') is null then null
        when trim({{ col }}) ~ '(Z|[+-][0-9]{2}(:?[0-9]{2})?)$' then trim({{ col }})::timestamptz
        else trim({{ col }})::timestamp at time zone 'UTC'
    end
{%- endmacro %}

{#- Placeholder tokens used for "unknown" (P38, P40) -> null; otherwise trimmed text. -#}
{% macro clean_text(col) -%}
    case
        when lower(trim({{ col }})) in ('', 'n/a', 'null', '-', 'none') then null
        else regexp_replace(trim({{ col }}), '\s+', ' ', 'g')
    end
{%- endmacro %}

{#- Lower-case, accent-folded, single-spaced name used as a comparison key only.
    The data contains exactly three non-ASCII letters (é, ë, ü), so an explicit map
    is complete and needs no database extension. -#}
{% macro name_key(col) -%}
    translate(lower(regexp_replace(trim({{ col }}), '\s+', ' ', 'g')), 'éëü', 'eeu')
{%- endmacro %}

{#- LinkedIn profile URL in any of its 6 shapes -> lower-case slug (P35).
    'http://linkedin.com/in/Ravi-Nair-ZZB96?trk=public' -> 'ravi-nair-zzb96' -#}
{% macro linkedin_slug(col) -%}
    lower((regexp_match({{ col }}, 'linkedin\.com/in/([^/?#]+)', 'i'))[1])
{%- endmacro %}

{#- City text -> lookup key: placeholders out, lower-case, strip LinkedIn's ' Area'
    suffix and a trailing country (P42). The key is mapped to a canonical city via
    the city_aliases seed. -#}
{% macro city_key(col) -%}
    regexp_replace(
        regexp_replace(lower({{ clean_text(col) }}), '\s+area$', ''),
        ',\s*(uk|germany|uae)$', '')
{%- endmacro %}

{#- Phone text -> E.164 (P38, P39). All numbers in the data are US numbers:
    11 digits starting with 1 keep their country code, 10 digits get +1. Anything
    else becomes null (a test checks that nothing real is dropped). -#}
{% macro phone_e164(col) -%}
    case
        when length(regexp_replace({{ col }}, '[^0-9]', '', 'g')) = 11
             and regexp_replace({{ col }}, '[^0-9]', '', 'g') like '1%'
            then '+' || regexp_replace({{ col }}, '[^0-9]', '', 'g')
        when length(regexp_replace({{ col }}, '[^0-9]', '', 'g')) = 10
            then '+1' || regexp_replace({{ col }}, '[^0-9]', '', 'g')
    end
{%- endmacro %}

{#- Seconds between two timestamps, rounded to milliseconds. -#}
{% macro seconds_between(start_col, end_col) -%}
    round(extract(epoch from ({{ end_col }} - {{ start_col }}))::numeric, 3)
{%- endmacro %}
