-- Grain: one row per workspace signup (raw/marketing/signup_attribution.csv).
-- Channel rule, applied to first and last touch alike (seeds hold the mappings):
--   1. campaign -> channel (utm_campaigns)   the campaign is the most specific tag and is
--      always consistent with the ad platform (test: assert_attribution_source_matches_campaign)
--   2. else utm_source -> channel (utm_sources)
--   3. else referrer -> channel (referrer_channels): google.com = organic_search, partner blog = referral
--   4. else direct
-- Medium is not used (P28: e.g. LinkedIn traffic tagged 'cpc'); kept normalised for reference.
-- A signup with no last-touch UTM never has a first-touch UTM either, so its last touch
-- falls back to the same referrer rule.
with src as (
    select
        workspace_id,
        {{ to_utc('signup_at') }} as signup_at,
        -- P27/P28/P29: case, hyphen and spelling variants
        nullif(lower(trim(first_utm_source)), '') as first_utm_source,
        nullif(replace(lower(trim(first_utm_medium)), '-', '_'), '') as first_utm_medium,
        nullif(replace(lower(trim(first_utm_campaign)), '-', '_'), '') as first_utm_campaign,
        nullif(lower(trim(first_referrer)), '') as first_referrer,
        nullif(lower(trim(last_utm_source)), '') as last_utm_source,
        nullif(replace(lower(trim(last_utm_medium)), '-', '_'), '') as last_utm_medium,
        nullif(replace(lower(trim(last_utm_campaign)), '-', '_'), '') as last_utm_campaign,
        nullif(trim(landing_page), '') as landing_page
    from {{ source('raw', 'signup_attribution') }}
)

select
    s.workspace_id,
    s.signup_at,
    s.landing_page,
    s.first_utm_source,
    s.first_utm_medium,
    s.first_utm_campaign,
    s.first_referrer,
    -- P30: no UTM -> referrer -> direct
    coalesce(fc.channel, fs.channel, r.channel, 'direct') as first_touch_channel,
    s.last_utm_source,
    s.last_utm_medium,
    s.last_utm_campaign,
    coalesce(lc.channel, ls.channel, r.channel, 'direct') as last_touch_channel
from src as s
left join {{ ref('utm_campaigns') }} as fc on fc.campaign = s.first_utm_campaign
left join {{ ref('utm_sources') }} as fs on fs.utm_source = s.first_utm_source
left join {{ ref('utm_campaigns') }} as lc on lc.campaign = s.last_utm_campaign
left join {{ ref('utm_sources') }} as ls on ls.utm_source = s.last_utm_source
left join {{ ref('referrer_channels') }} as r on r.referrer = s.first_referrer
