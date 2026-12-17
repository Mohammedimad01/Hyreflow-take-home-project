-- Grain: one row per workspace (73). The workspace dimension: who they are, how they
-- found us, and where they stand at the end of the data (30 Nov 2026).
--   customer_status  internal          internal / test workspace (excluded from customer metrics)
--                    paying            has an active subscription at data end
--                    churned           paid before, no active subscription at data end
--                    free              never had a subscription
--   current_plan     from billing at data end (P03), not workspaces.plan
with nov as (
    select * from {{ ref('fct_mrr_monthly') }} where month = (select max(month_start) from {{ ref('int_months') }})
),

subs as (
    select workspace_id, min(valid_from) as first_subscription_at, count(*) as subscriptions
    from {{ ref('int_subscription_periods') }} group by 1
),

paid as (
    select workspace_id, min(issued_at) as first_paid_invoice_at,
           sum(amount_usd) filter (where is_collected) as collected_to_date_usd
    from {{ ref('stg_invoices') }} where is_collected group by 1
),

activity as (
    select workspace_id, count(*) as runs, count(*) filter (where not is_free_repeat) as runs_executed,
           max(created_at) as last_run_at, sum(credit_revenue_usd) as credit_revenue_to_date_usd,
           sum(provider_cost_usd) as provider_cost_to_date_usd
    from {{ ref('fct_enrich_runs') }} group by 1
)

select
    w.workspace_id,
    w.workspace_name,
    w.created_at as signup_at,
    date_trunc('month', w.created_at)::date as signup_month,
    w.is_internal,
    w.internal_reason,
    w.is_byok,
    w.byok_source,
    case
        when w.is_internal then 'internal'
        when coalesce(n.mrr_usd, 0) > 0 then 'paying'
        when s.workspace_id is not null then 'churned'
        else 'free'
    end as customer_status,
    coalesce(n.plan, 'free') as current_plan,
    n.billing_period as current_billing_period,
    coalesce(n.mrr_usd, 0) as current_mrr_usd,
    coalesce(n.mrr_unpaid_usd, 0) as current_mrr_unpaid_usd,
    w.plan_label as plan_label_in_app,
    s.first_subscription_at,
    coalesce(s.subscriptions, 0) as subscriptions,
    p.first_paid_invoice_at,
    p.first_paid_invoice_at is not null as has_ever_paid,
    coalesce(p.collected_to_date_usd, 0) as collected_to_date_usd,
    a.first_touch_channel,
    a.last_touch_channel,
    a.first_utm_campaign,
    a.last_utm_campaign,
    a.landing_page,
    coalesce(x.runs, 0) as runs,
    coalesce(x.runs_executed, 0) as runs_executed,
    x.last_run_at,
    coalesce(x.credit_revenue_to_date_usd, 0) as credit_revenue_to_date_usd,
    coalesce(x.provider_cost_to_date_usd, 0) as provider_cost_to_date_usd
from {{ ref('int_workspaces') }} as w
left join nov as n using (workspace_id)
left join subs as s using (workspace_id)
left join paid as p using (workspace_id)
left join activity as x using (workspace_id)
left join {{ ref('stg_signup_attribution') }} as a using (workspace_id)
