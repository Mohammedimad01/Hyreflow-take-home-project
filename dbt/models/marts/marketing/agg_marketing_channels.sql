-- Grain: one row per attribution model (first_touch, last_touch) and channel.
-- Which channels bring customers who actually pay, and what each one costs.
--
-- Primary model: FIRST touch. The question is which channel *brings* customers. In all 15
-- signups where first and last touch differ, the last touch is a Google search: people who
-- already know us searching for us. Last touch would hand Google the credit for customers
-- LinkedIn / Meta / organic brought in. Last touch is kept alongside for comparison.
--
-- Customer workspaces only (internal excluded). Definitions:
--   paying_customers      ever paid at least one invoice (cash actually received)
--   paying_now            active subscription at 30 Nov 2026
--   collected_usd         subscription cash collected to date (paid invoices)
--   spend_usd             all ad spend Jun - Nov 2026 for the channel's campaigns, in USD
--                         (AED converted, P31). Organic, referral, direct and email: $0
--                         (no cost data; email/newsletter costs are not in the data).
--   cac_usd               spend / paying customers (cost to acquire one paying customer)
--   payback_months        CAC / average MRR of the channel's customers paying now
with ws as (
    select * from {{ ref('dim_workspaces') }} where not is_internal
),

attributed as (
    select 'first_touch' as attribution_model, first_touch_channel as channel, ws.* from ws
    union all
    select 'last_touch', last_touch_channel, ws.* from ws
),

spend as (
    select c.channel, sum(s.spend_usd) as spend_usd, sum(s.clicks) as clicks
    from {{ ref('stg_ad_spend') }} as s
    join {{ ref('utm_campaigns') }} as c using (campaign)
    group by 1
),

channels as (
    select m.attribution_model, c.channel
    from (values ('first_touch'), ('last_touch')) as m (attribution_model)
    cross join (select distinct first_touch_channel as channel from ws
                union select distinct last_touch_channel from ws) as c
)

select
    ch.attribution_model,
    ch.channel,
    count(a.workspace_id) as signups,
    count(a.workspace_id) filter (where a.has_ever_paid) as paying_customers,
    round(100.0 * count(a.workspace_id) filter (where a.has_ever_paid) / nullif(count(a.workspace_id), 0), 1) as signup_to_paid_pct,
    count(a.workspace_id) filter (where a.customer_status = 'paying') as paying_now,
    coalesce(sum(a.current_mrr_usd), 0) as mrr_now_usd,
    coalesce(sum(a.collected_to_date_usd), 0) as collected_usd,
    round(coalesce(sum(a.credit_revenue_to_date_usd), 0), 2) as credit_revenue_usd,
    round(coalesce(sp.spend_usd, 0), 2) as spend_usd,
    coalesce(sp.clicks, 0) as clicks,
    round(sp.spend_usd / nullif(count(a.workspace_id), 0), 2) as cost_per_signup_usd,
    round(sp.spend_usd / nullif(count(a.workspace_id) filter (where a.has_ever_paid), 0), 2) as cac_usd,
    round(
        (sp.spend_usd / nullif(count(a.workspace_id) filter (where a.has_ever_paid), 0))
        / nullif(avg(a.current_mrr_usd) filter (where a.customer_status = 'paying'), 0), 1
    ) as payback_months
from channels as ch
left join attributed as a on a.attribution_model = ch.attribution_model and a.channel = ch.channel
left join spend as sp on sp.channel = ch.channel
group by ch.attribution_model, ch.channel, sp.spend_usd, sp.clicks
