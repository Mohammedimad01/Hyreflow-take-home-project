-- Grain: one row per provider, month and workspace that made quota-counting calls.
-- Who is eating the quota.
with usage as (
    select provider, call_month as month, workspace_id, count(*) as quota_calls
    from {{ ref('fct_provider_calls') }}
    where counts_toward_quota
    group by 1, 2, 3
)

select
    u.provider,
    u.month,
    u.workspace_id,
    w.workspace_name,
    w.is_internal,
    u.quota_calls,
    round(100.0 * u.quota_calls / sum(u.quota_calls) over (partition by u.provider, u.month), 2) as pct_of_provider_month,
    q.monthly_quota_calls,
    round(100.0 * u.quota_calls / q.monthly_quota_calls, 2) as pct_of_quota
from usage as u
join {{ ref('int_workspaces') }} as w using (workspace_id)
join {{ ref('stg_provider_quotas') }} as q on q.provider = u.provider and q.quota_month = u.month
