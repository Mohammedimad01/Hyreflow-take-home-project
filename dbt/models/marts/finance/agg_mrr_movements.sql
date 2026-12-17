-- Grain: one row per month. The MRR bridge: opening + new + expansion + reactivation
-- - contraction - churn = closing (test assert_mrr_bridge_balances).
select
    month,
    sum(prev_mrr_usd) as opening_mrr_usd,
    sum(mrr_change_usd) filter (where movement = 'new') as new_mrr_usd,
    sum(mrr_change_usd) filter (where movement = 'expansion') as expansion_mrr_usd,
    sum(mrr_change_usd) filter (where movement = 'reactivation') as reactivation_mrr_usd,
    sum(mrr_change_usd) filter (where movement = 'contraction') as contraction_mrr_usd,
    sum(mrr_change_usd) filter (where movement = 'churn') as churned_mrr_usd,
    sum(mrr_usd) as closing_mrr_usd,
    sum(mrr_usd) * 12 as closing_arr_usd,
    count(*) filter (where mrr_usd > 0) as paying_workspaces,
    count(*) filter (where movement = 'new') as new_paying_workspaces,
    count(*) filter (where movement = 'churn') as churned_workspaces,
    count(*) filter (where movement = 'expansion') as expanded_workspaces,
    sum(mrr_unpaid_usd) as unpaid_mrr_usd,
    count(*) filter (where mrr_unpaid_usd > 0) as unpaid_workspaces
from {{ ref('fct_mrr_monthly') }}
group by month
order by month
