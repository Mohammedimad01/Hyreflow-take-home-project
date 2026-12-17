-- Grain: one row per workspace and leak type (only where the amount is non-zero).
-- Every place money due to us is not arriving, or money is going out with nothing back.
--   unpaid_invoice_active_sub   failed invoice on a subscription that is still active at data
--                               end: the customer keeps access without paying (P24)
--   unpaid_invoice_ended_sub    failed invoice on a subscription that later ended: never collected
--   refunded_invoice            subscription fee paid then refunded (P25)
--   credit_refunds              usage credits refunded by support (P20), at the plan price
--   usage_after_cancellation    provider cost of runs made after the workspace cancelled and
--                               had no active subscription (product access not revoked)
--   internal_usage_cost         provider cost of internal / test workspaces (P04)
--   free_plan_usage_cost        provider cost of non-internal workspaces with no paid plan at
--                               the time of the run (excluding post-cancellation, counted above)
--   overcharge_owed_to_customer over-charged credits still owed back (P19): a liability, not
--                               lost revenue, but a customer-trust problem
-- Amounts in USD. Usage-based amounts cover Sep - Nov 2026 (the only months with usage data).
with
failed as (
    select
        i.workspace_id,
        case when s.ended_at is null or s.ended_at >= timestamptz '{{ var("data_end_utc") }}'
             then 'unpaid_invoice_active_sub' else 'unpaid_invoice_ended_sub' end as leak_type,
        sum(i.amount_usd) as amount_usd,
        count(*) as items,
        string_agg(i.invoice_id, ', ' order by i.invoice_id) as detail
    from {{ ref('stg_invoices') }} as i
    join {{ ref('stg_subscriptions') }} as s using (subscription_id)
    where i.status = 'failed'
    group by 1, 2
),

refunded as (
    select workspace_id, 'refunded_invoice' as leak_type, sum(amount_usd) as amount_usd, count(*) as items,
           string_agg(invoice_id, ', ' order by invoice_id) as detail
    from {{ ref('stg_invoices') }}
    where status = 'refunded'
    group by 1
),

runs as (
    select
        workspace_id,
        sum(credits_refunded * usd_per_credit) as credit_refunds_usd,
        count(*) filter (where credits_refunded > 0) as refunded_runs,
        sum(provider_cost_usd) filter (where is_after_cancellation) as after_cancel_cost_usd,
        count(*) filter (where is_after_cancellation) as after_cancel_runs,
        sum(provider_cost_usd) filter (where is_internal) as internal_cost_usd,
        count(*) filter (where is_internal) as internal_runs,
        sum(provider_cost_usd) filter (where not is_internal and billing_plan_at_run = 'free' and not is_after_cancellation) as free_cost_usd,
        count(*) filter (where not is_internal and billing_plan_at_run = 'free' and not is_after_cancellation) as free_runs,
        sum(overcharge_owed_usd) as overcharge_owed_usd,
        count(*) filter (where credits_owed_back > 0) as overcharged_runs
    from {{ ref('fct_enrich_runs') }}
    group by 1
),

usage_leaks as (
    select workspace_id, 'credit_refunds' as leak_type, credit_refunds_usd as amount_usd, refunded_runs as items, null as detail from runs
    union all select workspace_id, 'usage_after_cancellation', after_cancel_cost_usd, after_cancel_runs, null from runs
    union all select workspace_id, 'internal_usage_cost', internal_cost_usd, internal_runs, null from runs
    union all select workspace_id, 'free_plan_usage_cost', free_cost_usd, free_runs, null from runs
    union all select workspace_id, 'overcharge_owed_to_customer', overcharge_owed_usd, overcharged_runs, null from runs
),

all_leaks as (
    select * from failed
    union all select * from refunded
    union all select * from usage_leaks
)

select
    l.workspace_id,
    w.workspace_name,
    w.is_internal,
    l.leak_type,
    round(l.amount_usd, 2) as amount_usd,
    l.items,
    l.detail
from all_leaks as l
join {{ ref('int_workspaces') }} as w using (workspace_id)
where l.amount_usd > 0
