-- Grain: one row per workspace and month (May - Nov 2026), from the signup month.
-- Unit economics: what each workspace earned us and what it cost us in provider fees.
--   subscription_revenue_usd  monthly value of each subscription x the share of the month
--                             it was active (prorated to the second; annual = price / 12).
--                             Revenue as earned, not as invoiced (an annual plan is not
--                             12 months of revenue in the month it is paid).
--   credit_revenue_usd        net credits x plan price per credit, for runs created in the
--                             month (fct_enrich_runs). Usage only exists from Sep 2026.
--   provider_cost_usd         what we paid data providers for the workspace's runs. BYOK
--                             calls cost us nothing (the customer's own keys).
--   gross_margin_usd          revenue - provider cost. Provider fees are the only cost in
--                             the data (no hosting, support or salaries), so this is a
--                             contribution margin before other costs.
--   billed / collected        cash view from invoices issued in the month (non-void).
with spine as (
    select w.workspace_id, w.workspace_name, w.is_internal, w.is_byok, m.*
    from {{ ref('int_workspaces') }} as w
    join {{ ref('int_months') }} as m on m.month_end_ts >= w.created_at
),

subscription_revenue as (
    select
        sp.workspace_id,
        sp.month_start,
        sum(
            s.monthly_value_usd
            * extract(epoch from least(s.valid_to, sp.next_month_start::timestamptz)
                                 - greatest(s.valid_from, sp.month_start::timestamptz))
            / extract(epoch from sp.next_month_start::timestamptz - sp.month_start::timestamptz)
        ) as subscription_revenue_usd
    from spine as sp
    join {{ ref('int_subscription_periods') }} as s
        on s.workspace_id = sp.workspace_id
        and s.valid_from < sp.next_month_start::timestamptz
        and s.valid_to > sp.month_start::timestamptz
    group by 1, 2
),

usage as (
    select
        workspace_id,
        created_month as month_start,
        count(*) as runs,
        count(*) filter (where not is_free_repeat) as runs_executed,
        count(*) filter (where is_free_repeat) as runs_free_repeat,
        sum(row_count) filter (where not is_free_repeat) as rows_requested,
        sum(quota_calls) as quota_calls,
        sum(provider_calls) as provider_calls,
        sum(credits_net) as credits_net,
        sum(credit_revenue_usd) as credit_revenue_usd,
        sum(provider_cost_usd) as provider_cost_usd
    from {{ ref('fct_enrich_runs') }}
    group by 1, 2
),

invoices as (
    select
        workspace_id,
        date_trunc('month', issued_at)::date as month_start,
        sum(amount_usd) as billed_usd,
        sum(amount_usd) filter (where is_collected) as collected_usd,
        sum(amount_usd) filter (where status = 'failed') as failed_usd
    from {{ ref('stg_invoices') }}
    where not is_void
    group by 1, 2
)

select
    sp.workspace_id,
    sp.workspace_name,
    sp.month_start as month,
    sp.is_internal,
    sp.is_byok,
    mrr.plan as plan_at_month_end,
    mrr.mrr_usd as mrr_at_month_end_usd,
    sp.month_start >= date_trunc('month', timestamptz '{{ var("usage_start_utc") }}')::date as has_usage_data,
    coalesce(u.runs, 0) as runs,
    coalesce(u.runs_executed, 0) as runs_executed,
    coalesce(u.runs_free_repeat, 0) as runs_free_repeat,
    coalesce(u.rows_requested, 0) as rows_requested,
    coalesce(u.provider_calls, 0) as provider_calls,
    coalesce(u.quota_calls, 0) as quota_calls,
    coalesce(u.credits_net, 0) as credits_net,
    round(coalesce(sr.subscription_revenue_usd, 0), 2) as subscription_revenue_usd,
    round(coalesce(u.credit_revenue_usd, 0), 2) as credit_revenue_usd,
    round(coalesce(sr.subscription_revenue_usd, 0) + coalesce(u.credit_revenue_usd, 0), 2) as revenue_usd,
    round(coalesce(u.provider_cost_usd, 0), 2) as provider_cost_usd,
    round(coalesce(sr.subscription_revenue_usd, 0) + coalesce(u.credit_revenue_usd, 0)
          - coalesce(u.provider_cost_usd, 0), 2) as gross_margin_usd,
    coalesce(i.billed_usd, 0) as billed_usd,
    coalesce(i.collected_usd, 0) as collected_usd,
    coalesce(i.failed_usd, 0) as failed_usd
from spine as sp
left join {{ ref('fct_mrr_monthly') }} as mrr on mrr.workspace_id = sp.workspace_id and mrr.month = sp.month_start
left join subscription_revenue as sr on sr.workspace_id = sp.workspace_id and sr.month_start = sp.month_start
left join usage as u on u.workspace_id = sp.workspace_id and u.month_start = sp.month_start
left join invoices as i on i.workspace_id = sp.workspace_id and i.month_start = sp.month_start
