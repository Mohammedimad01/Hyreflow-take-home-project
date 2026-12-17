-- Grain: one row per provider call, duplicates removed (271,010 rows).
-- counts_toward_quota (DATA.md): our keys (managed) AND HTTP 200, hit or miss. BYOK calls
-- and errors (429 rate limit, 503) do not count. Internal workspaces' calls DO count:
-- they use our keys and burn real quota.
select
    c.call_id,
    c.run_id,
    c.workspace_id,
    c.provider,
    c.field,
    c.called_at,
    c.called_at::date as call_date,
    date_trunc('month', c.called_at)::date as call_month,
    c.latency_ms,
    c.http_status,
    c.outcome,
    c.key_type,
    c.counts_toward_quota,
    c.is_rate_limited,
    c.credits,
    c.cost_usd,
    w.is_internal,
    c.schema_version
from {{ ref('stg_provider_calls') }} as c
join {{ ref('int_workspaces') }} as w using (workspace_id)
