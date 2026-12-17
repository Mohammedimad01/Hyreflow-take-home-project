-- Grain: one row per workspace and month (May - Nov 2026), from the workspace's signup month.
--
-- MRR definition: the monthly value of the subscription active at the LAST INSTANT of the
-- month (annual plans = price / 12, P26). Credit (usage) revenue is not recurring, so it is
-- not MRR; it is reported separately in fct_workspace_monthly. Internal workspaces have no
-- subscriptions, so they never carry MRR.
-- MRR counts what is contracted. mrr_unpaid_usd flags the part whose latest invoice failed
-- (P24): contracted but not being collected.
-- Movement (vs previous month end):
--   new          0 -> >0, never paid before       reactivation  0 -> >0, paid before
--   expansion    up (e.g. upgrade)                contraction   down, still > 0
--   churn        >0 -> 0                          retained      unchanged > 0
with spine as (
    select w.workspace_id, w.is_internal, m.month_start, m.month_end_ts
    from {{ ref('int_workspaces') }} as w
    join {{ ref('int_months') }} as m on m.month_end_ts >= w.created_at
),

active as (
    select
        sp.workspace_id,
        sp.month_start,
        s.subscription_id,
        s.plan,
        s.billing_period,
        coalesce(s.monthly_value_usd, 0) as mrr_usd
    from spine as sp
    left join {{ ref('int_subscription_periods') }} as s
        on s.workspace_id = sp.workspace_id
        and sp.month_end_ts >= s.valid_from
        and sp.month_end_ts < s.valid_to
),

latest_invoice as (
    -- latest non-void invoice of the subscription issued by the month end
    select distinct on (a.workspace_id, a.month_start)
        a.workspace_id, a.month_start, i.status as latest_invoice_status
    from active as a
    join {{ ref('int_months') }} as m using (month_start)
    join {{ ref('stg_invoices') }} as i
        on i.subscription_id = a.subscription_id and not i.is_void and i.issued_at <= m.month_end_ts
    order by a.workspace_id, a.month_start, i.issued_at desc, i.invoice_id desc
),

with_prev as (
    select
        a.*,
        sp.is_internal,
        coalesce(lag(a.mrr_usd) over (partition by a.workspace_id order by a.month_start), 0) as prev_mrr_usd,
        coalesce(max(a.mrr_usd) over (
            partition by a.workspace_id order by a.month_start rows between unbounded preceding and 1 preceding
        ), 0) > 0 as had_mrr_before
    from active as a
    join spine as sp using (workspace_id, month_start)
)

select
    p.workspace_id,
    p.month_start as month,
    p.is_internal,
    p.subscription_id,
    coalesce(p.plan, 'free') as plan,
    p.billing_period,
    p.mrr_usd,
    p.prev_mrr_usd,
    p.mrr_usd - p.prev_mrr_usd as mrr_change_usd,
    case
        when p.prev_mrr_usd = 0 and p.mrr_usd > 0 and not p.had_mrr_before then 'new'
        when p.prev_mrr_usd = 0 and p.mrr_usd > 0 then 'reactivation'
        when p.prev_mrr_usd > 0 and p.mrr_usd = 0 then 'churn'
        when p.mrr_usd > p.prev_mrr_usd then 'expansion'
        when p.mrr_usd < p.prev_mrr_usd then 'contraction'
        when p.mrr_usd > 0 then 'retained'
        else 'none'
    end as movement,
    li.latest_invoice_status,
    case when li.latest_invoice_status = 'failed' then p.mrr_usd else 0 end as mrr_unpaid_usd
from with_prev as p
left join latest_invoice as li using (workspace_id, month_start)
