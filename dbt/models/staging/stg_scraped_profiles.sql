-- Grain: one row per scraped public profile (raw/people/scraped_profiles.csv).
with src as (
    select
        id as scraped_id,
        regexp_replace(trim(name), '\s+', ' ', 'g') as full_name,
        trim(headline) as headline,
        -- P43: no title/company columns. The headline is 'Title at|@|| Company' or just 'Title'.
        trim(regexp_replace(headline, '\s+(at|@|\|)\s+.*$', '')) as title_part,
        nullif(trim(substring(headline from '\s(?:at|@|\|)\s(.*)$')), '') as company,
        location as city_raw,
        profile_url,
        {{ to_utc('scraped_at') }} as scraped_at
    from {{ source('raw', 'scraped_profiles') }}
)

select
    s.scraped_id,
    s.full_name,
    {{ name_key('s.full_name') }} as name_key,
    t.title,  -- P44
    s.title_part as title_raw,
    s.company,
    s.headline,
    c.city,   -- P42 (incl. LinkedIn's ' Area' suffix)
    s.city_raw,
    s.profile_url as linkedin_url,
    {{ linkedin_slug('s.profile_url') }} as linkedin_slug,  -- P35
    s.scraped_at
from src as s
left join {{ ref('title_aliases') }} as t on t.title_raw = s.title_part
left join {{ ref('city_aliases') }} as c on c.city_key = {{ city_key('s.city_raw') }}
