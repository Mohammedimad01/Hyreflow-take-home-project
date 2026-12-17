-- The MRR bridge must add up: opening + every movement = closing, and each month opens
-- where the previous one closed.
with m as (
    select *, lag(closing_mrr_usd) over (order by month) as prev_closing
    from {{ ref('agg_mrr_movements') }}
)

select month, opening_mrr_usd, prev_closing, closing_mrr_usd
from m
where opening_mrr_usd + coalesce(new_mrr_usd, 0) + coalesce(expansion_mrr_usd, 0)
      + coalesce(reactivation_mrr_usd, 0) + coalesce(contraction_mrr_usd, 0) + coalesce(churned_mrr_usd, 0)
      <> closing_mrr_usd
   or (prev_closing is not null and opening_mrr_usd <> prev_closing)
