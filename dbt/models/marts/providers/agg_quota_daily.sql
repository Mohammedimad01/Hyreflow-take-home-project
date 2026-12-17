-- Grain: one row per provider and day, 1 Sep - 30 Nov 2026 (every day, zeros included).
-- Calls that count toward the monthly quota, the month-to-date running total, and how
-- much of that month's quota it has used.
with days as (
    select d::date as day
    from generate_series(timestamptz '{{ var("usage_start_utc") }}',
                         timestamptz '{{ var("data_end_utc") }}' - interval '1 day', interval '1 day') as d
),

providers as (
    select distinct provider from {{ ref('stg_provider_quotas') }}
),

daily as (
    select
        provider,
        call_date as day,
        count(*) filter (where counts_toward_quota) as quota_calls,
        count(*) filter (where counts_toward_quota and is_internal) as internal_quota_calls,
        count(*) filter (where is_rate_limited) as rate_limited_calls
    from {{ ref('fct_provider_calls') }}
    group by 1, 2
)

select
    p.provider,
    d.day,
    date_trunc('month', d.day)::date as month,
    coalesce(x.quota_calls, 0) as quota_calls,
    coalesce(x.internal_quota_calls, 0) as internal_quota_calls,
    coalesce(x.rate_limited_calls, 0) as rate_limited_calls,
    sum(coalesce(x.quota_calls, 0)) over (
        partition by p.provider, date_trunc('month', d.day) order by d.day
    ) as month_to_date_calls,
    q.monthly_quota_calls,
    round(100.0 * sum(coalesce(x.quota_calls, 0)) over (
        partition by p.provider, date_trunc('month', d.day) order by d.day
    ) / q.monthly_quota_calls, 2) as month_to_date_pct_of_quota
from providers as p
cross join days as d
join {{ ref('stg_provider_quotas') }} as q
    on q.provider = p.provider and q.quota_month = date_trunc('month', d.day)::date
left join daily as x on x.provider = p.provider and x.day = d.day
