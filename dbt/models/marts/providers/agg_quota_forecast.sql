-- Grain: one row per provider. Will we run out of quota in December 2026?
--
-- Two projections of quota-counting calls for the 31 days of December:
--   flat   average daily calls over the last 28 days (Nov 3-30: exactly four weeks, so
--          weekends are weighted correctly) x 31.
--   trend  least-squares line through the daily calls of the last 8 weeks (or since the
--          provider launched, if later), extended through December. Captures growth.
-- run_out_date_* = first December day on which cumulative projected calls exceed the
-- quota (null if they never do). November's actual overrun date is shown for comparison.
-- Simple, explainable models on purpose: 13 weeks of history do not support seasonality.
with history as (
    select provider, day, quota_calls, (day - date '2026-12-01') as x
    from {{ ref('agg_quota_daily') }}
),

launch as (
    select provider, min(day) filter (where quota_calls > 0) as first_day from history group by 1
),

fit as (
    select
        h.provider,
        avg(h.quota_calls) filter (where h.day >= date '2026-11-03') as avg_daily_last_28d,
        (regr_slope(h.quota_calls, h.x) filter (where h.day >= greatest(date '2026-10-06', l.first_day)))::numeric as slope_per_day,
        (regr_intercept(h.quota_calls, h.x) filter (where h.day >= greatest(date '2026-10-06', l.first_day)))::numeric as intercept
    from history as h
    join launch as l using (provider)
    group by h.provider
),

december as (
    select
        f.provider,
        d::date as day,
        f.avg_daily_last_28d as flat_calls,
        greatest(f.intercept + f.slope_per_day * (d::date - date '2026-12-01'), 0) as trend_calls
    from fit as f
    cross join generate_series(date '2026-12-01', date '2026-12-31', interval '1 day') as d
),

cumulative as (
    select
        provider,
        day,
        sum(flat_calls) over (partition by provider order by day) as cum_flat,
        sum(trend_calls) over (partition by provider order by day) as cum_trend
    from december
),

november as (
    select
        provider,
        max(month_to_date_calls) as nov_quota_calls,
        min(day) filter (where month_to_date_pct_of_quota > 100) as nov_quota_exceeded_on
    from {{ ref('agg_quota_daily') }}
    where month = date '2026-11-01'
    group by provider
)

select
    f.provider,
    q.monthly_quota_calls as dec_quota_calls,
    n.nov_quota_calls,
    round(100.0 * n.nov_quota_calls / qn.monthly_quota_calls, 1) as nov_pct_of_quota,
    n.nov_quota_exceeded_on,
    round(f.avg_daily_last_28d, 1) as avg_daily_last_28d,
    round(f.slope_per_day, 3) as trend_slope_calls_per_day,
    round(max(c.cum_flat)) as dec_projected_flat,
    round(100.0 * max(c.cum_flat) / q.monthly_quota_calls, 1) as dec_pct_flat,
    min(c.day) filter (where c.cum_flat > q.monthly_quota_calls) as run_out_date_flat,
    round(max(c.cum_trend)) as dec_projected_trend,
    round(100.0 * max(c.cum_trend) / q.monthly_quota_calls, 1) as dec_pct_trend,
    min(c.day) filter (where c.cum_trend > q.monthly_quota_calls) as run_out_date_trend
from fit as f
join cumulative as c using (provider)
join november as n using (provider)
join {{ ref('stg_provider_quotas') }} as q on q.provider = f.provider and q.quota_month = date '2026-12-01'
join {{ ref('stg_provider_quotas') }} as qn on qn.provider = f.provider and qn.quota_month = date '2026-11-01'
group by f.provider, q.monthly_quota_calls, qn.monthly_quota_calls, n.nov_quota_calls, n.nov_quota_exceeded_on,
         f.avg_daily_last_28d, f.slope_per_day
