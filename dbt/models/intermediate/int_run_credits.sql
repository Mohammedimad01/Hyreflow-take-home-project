-- Grain: one row per run. Credit ledger reconciled against the provider calls.
with ledger as (
    select
        run_id,
        sum(credits) filter (where kind = 'reserve') as credits_reserved,
        sum(credits) filter (where kind = 'charge') as credits_charged,
        sum(credits) filter (where kind = 'release') as credits_released,
        sum(credits) filter (where kind = 'refund') as credits_refunded,
        min(entry_at) filter (where kind = 'charge') as charged_at,
        min(entry_at) filter (where kind = 'refund') as refunded_at
    from {{ ref('stg_credit_ledger') }}
    group by run_id
),

calls as (
    select
        run_id,
        count(*) as provider_calls,
        sum(credits) as call_credits,
        sum(cost_usd) as provider_cost_usd
    from {{ ref('stg_provider_calls') }}
    group by run_id
)

select
    r.run_id,
    r.workspace_id,
    coalesce(l.credits_reserved, 0) as credits_reserved,
    coalesce(l.credits_charged, 0) as credits_charged,
    coalesce(l.credits_released, 0) as credits_released,
    coalesce(l.credits_refunded, 0) as credits_refunded,
    l.charged_at,
    l.refunded_at,
    coalesce(c.provider_calls, 0) as provider_calls,
    coalesce(c.call_credits, 0) as call_credits,
    coalesce(c.provider_cost_usd, 0) as provider_cost_usd,
    -- P18: reserved, then never charged or released (the run stalled): credits held forever
    coalesce(l.credits_reserved, 0) > 0
        and l.credits_charged is null and l.credits_released is null as has_open_reservation,
    -- P19: the customer should pay for the credits their calls earned. Where the ledger
    -- charged more (32 runs, all on 2026-11-03) the excess is an over-charge, not revenue.
    least(coalesce(l.credits_charged, 0), coalesce(c.call_credits, 0)) as credits_due,
    greatest(coalesce(l.credits_charged, 0) - coalesce(c.call_credits, 0), 0) as credits_overcharged,
    -- P20: refunds are support credits issued days later. A refund can also cover an
    -- over-charge (run_005653: over-charged 1, then refunded in full), so net revenue is
    -- what the customer still pays after refunds, capped at what their calls earned...
    least(coalesce(l.credits_charged, 0) - coalesce(l.credits_refunded, 0), coalesce(c.call_credits, 0)) as credits_net,
    -- ...and only an over-charge NOT already refunded is still owed back to the customer.
    greatest(
        coalesce(l.credits_charged, 0) - coalesce(l.credits_refunded, 0) - coalesce(c.call_credits, 0), 0
    ) as credits_owed_back
from {{ ref('stg_enrich_runs') }} as r
left join ledger as l using (run_id)
left join calls as c using (run_id)
