-- Grain: one row per day, platform and campaign (raw/marketing/ad_spend.csv).
select
    s.date::date as spend_date,
    s.platform as ad_platform,
    lower(trim(s.campaign)) as campaign,
    s.currency,
    s.spend::numeric(12, 2) as spend_local,
    -- P31: LinkedIn spend Jun-Sep is in AED; converted at the fixed peg (seed currency_rates)
    round(s.spend::numeric / fx.units_per_usd, 4) as spend_usd,
    s.clicks::integer as clicks
from {{ source('raw', 'ad_spend') }} as s
left join {{ ref('currency_rates') }} as fx on fx.currency = s.currency
