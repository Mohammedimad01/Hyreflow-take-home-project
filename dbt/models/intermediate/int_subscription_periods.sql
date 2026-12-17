-- Grain: one row per subscription, as a half-open interval [valid_from, valid_to).
-- The source of truth for "which paid plan was a workspace on at time t" (P03):
-- a workspace is on a paid plan while a subscription covers t, otherwise on free.
-- Upgrades end one subscription at the same instant the next starts, so intervals
-- never overlap (test assert_subscriptions_do_not_overlap).
select
    s.subscription_id,
    s.workspace_id,
    s.plan,
    s.billing_period,
    s.price_usd,
    s.monthly_value_usd,
    s.started_at as valid_from,
    coalesce(s.ended_at, 'infinity'::timestamptz) as valid_to,
    s.ended_at,
    s.end_reason,
    p.usd_per_credit
from {{ ref('stg_subscriptions') }} as s
join {{ ref('stg_plans') }} as p using (plan)
