-- Grain: one row per subscription (raw/billing/subscriptions.csv).
select
    subscription_id,
    workspace_id,
    plan,
    billing_period,
    price_usd::numeric(12, 2) as price_usd,
    -- P26: annual plans are billed once upfront; their monthly value is price / 12
    case billing_period
        when 'annual' then round(price_usd::numeric / 12, 2)
        else price_usd::numeric(12, 2)
    end as monthly_value_usd,
    {{ to_utc('started_at') }} as started_at,
    {{ to_utc('ended_at') }} as ended_at,
    nullif(end_reason, '') as end_reason
from {{ source('raw', 'subscriptions') }}
