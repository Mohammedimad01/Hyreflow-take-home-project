-- Grain: one row per enrichment run (request), Sep - Nov 2026. 9,546 rows.
-- Everything needed to say how fast enrichment is (Q1) and what each run earned and
-- cost (Q3). Definitions:
--   queue_seconds       created -> picked up by a worker (clamped at 0, P08). For a
--                       re-queued run this includes the time lost on dead workers (P09).
--   processing_seconds  picked up -> finished (final attempt).
--   total_seconds       what the customer waited: queue + processing. Null if never finished.
--   is_free_repeat      served from cache under the 15-minute rule (P10): ~1 s, no calls.
--                       Speed metrics should exclude these; they are not real work.
--   credit_revenue_usd  net credits (after over-charge cap and refunds, P19/P20) x the
--                       price per credit of the plan the workspace was PAYING for when the
--                       run was created (billing, not workspaces.plan, P03). Free = $0.
with calls as (
    select
        run_id,
        count(*) filter (where counts_toward_quota) as quota_calls,
        count(*) filter (where is_rate_limited) as rate_limited_calls,
        count(*) filter (where http_status = 503) as server_error_calls,
        count(*) filter (where field = 'phone') as phone_calls,
        count(*) filter (where outcome = 'hit') as hits
    from {{ ref('stg_provider_calls') }}
    group by run_id
),

cancelled as (
    select workspace_id, min(ended_at) as first_cancelled_at
    from {{ ref('stg_subscriptions') }}
    where end_reason = 'cancelled'
    group by workspace_id
)

select
    r.run_id,
    r.workspace_id,
    r.user_id,
    r.run_source,
    r.tool,
    r.created_at,
    r.created_at::date as created_date,
    date_trunc('month', r.created_at)::date as created_month,
    extract(hour from r.created_at)::integer as created_hour_utc,
    extract(isodow from r.created_at) >= 6 as is_weekend,
    r.started_at,
    r.finished_at,
    r.status,
    r.status = 'succeeded' as is_succeeded,
    f.is_free_repeat,
    f.served_from_run_id,
    r.attempt,
    r.requeue_count,
    r.is_requeued,
    r.has_clock_skew,
    r.row_count,
    r.wants_email,
    r.wants_linkedin,
    r.wants_phone,
    r.wants_company,
    cardinality(r.fields_requested) as fields_requested_count,
    r.queue_seconds,
    r.processing_seconds,
    r.total_seconds,
    c.provider_calls,
    coalesce(k.quota_calls, 0) as quota_calls,
    coalesce(k.rate_limited_calls, 0) as rate_limited_calls,
    coalesce(k.server_error_calls, 0) as server_error_calls,
    coalesce(k.phone_calls, 0) as phone_calls,
    coalesce(k.hits, 0) as provider_hits,
    c.provider_cost_usd,
    c.credits_reserved,
    c.credits_charged,
    c.credits_refunded,
    c.credits_due,
    c.credits_net,
    c.credits_overcharged,
    c.credits_owed_back,
    c.has_open_reservation,
    coalesce(s.plan, 'free') as billing_plan_at_run,
    s.subscription_id as subscription_id_at_run,
    coalesce(s.usd_per_credit, 0) as usd_per_credit,
    round(c.credits_net * coalesce(s.usd_per_credit, 0), 4) as credit_revenue_usd,
    round(c.credits_owed_back * coalesce(s.usd_per_credit, 0), 4) as overcharge_owed_usd,
    -- ran while the workspace had cancelled and had no active subscription (Q7 leak)
    -- coalesce: a workspace that never cancelled has no first_cancelled_at, and a null flag
    -- would silently drop its runs from any "not is_after_cancellation" filter
    coalesce(s.subscription_id is null and x.first_cancelled_at < r.created_at, false) as is_after_cancellation,
    w.is_byok,
    w.is_internal
from {{ ref('stg_enrich_runs') }} as r
join {{ ref('int_run_free_repeats') }} as f using (run_id)
join {{ ref('int_run_credits') }} as c using (run_id)
join {{ ref('int_workspaces') }} as w on w.workspace_id = r.workspace_id
left join calls as k using (run_id)
left join {{ ref('int_subscription_periods') }} as s
    on s.workspace_id = r.workspace_id
    and r.created_at >= s.valid_from
    and r.created_at < s.valid_to
left join cancelled as x on x.workspace_id = r.workspace_id
