-- Grain: one row per paid channel and month (Jun - Nov 2026). Spend in USD next to the
-- first-touch signups and paying customers that signed up in the same month.
with spend as (
    select c.channel, date_trunc('month', s.spend_date)::date as month,
           sum(s.spend_usd) as spend_usd, sum(s.clicks) as clicks
    from {{ ref('stg_ad_spend') }} as s
    join {{ ref('utm_campaigns') }} as c using (campaign)
    group by 1, 2
),

signups as (
    select first_touch_channel as channel, signup_month as month,
           count(*) as signups, count(*) filter (where has_ever_paid) as paying_customers
    from {{ ref('dim_workspaces') }}
    where not is_internal
    group by 1, 2
)

select
    s.channel,
    s.month,
    round(s.spend_usd, 2) as spend_usd,
    s.clicks,
    round(s.spend_usd / nullif(s.clicks, 0), 2) as cpc_usd,
    coalesce(g.signups, 0) as first_touch_signups,
    coalesce(g.paying_customers, 0) as first_touch_paying_customers
from spend as s
left join signups as g using (channel, month)
