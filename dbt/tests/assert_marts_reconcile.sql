-- Money and calls must not appear or disappear between layers. Counts must match exactly;
-- money is compared at cent precision, allowing half a cent of rounding per rounded row.
with checks as (
    select 'quota calls: daily mart vs calls' as check_name,
           (select sum(quota_calls) from {{ ref('agg_quota_daily') }})::numeric as mart_value,
           (select count(*) from {{ ref('stg_provider_calls') }} where counts_toward_quota)::numeric as source_value
    union all
    select 'quota calls: by-workspace mart vs calls',
           (select sum(quota_calls) from {{ ref('agg_quota_by_workspace') }}),
           (select count(*) from {{ ref('stg_provider_calls') }} where counts_toward_quota)
    union all
    select 'provider cost: workspace-month mart vs calls',
           (select round(sum(provider_cost_usd), 2) from {{ ref('fct_workspace_monthly') }}),
           (select round(sum(cost_usd), 2) from {{ ref('stg_provider_calls') }})
    union all
    select 'credit revenue: workspace-month mart vs runs',
           (select round(sum(credit_revenue_usd), 2) from {{ ref('fct_workspace_monthly') }}),
           (select round(sum(credit_revenue_usd), 2) from {{ ref('fct_enrich_runs') }})
    union all
    select 'runs: run fact vs staging',
           (select count(*) from {{ ref('fct_enrich_runs') }}),
           (select count(*) from {{ ref('stg_enrich_runs') }})
    union all
    select 'signups: each attribution model vs customer workspaces',
           (select sum(signups) / 2 from {{ ref('agg_marketing_channels') }}),
           (select count(*) from {{ ref('dim_workspaces') }} where not is_internal)
    union all
    select 'ad spend: channel mart vs ad spend',
           (select round(sum(spend_usd), 2) from {{ ref('agg_marketing_channels') }} where attribution_model = 'first_touch'),
           (select round(sum(spend_usd), 2) from {{ ref('stg_ad_spend') }})
    union all
    select 'MRR at Nov end: bridge vs workspace dimension',
           (select closing_mrr_usd from {{ ref('agg_mrr_movements') }} order by month desc limit 1),
           (select sum(current_mrr_usd) from {{ ref('dim_workspaces') }})
)

select *
from checks
where mart_value is null
   or source_value is null
   -- fct_workspace_monthly rounds every workspace-month (~400 rows): allow 0.5 cent each
   or abs(mart_value - source_value) > case when check_name like 'provider cost%' or check_name like 'credit revenue%'
                                            then 0.005 * (select count(*) from {{ ref('fct_workspace_monthly') }})
                                            when check_name like 'ad spend%' then 0.05
                                            else 0 end
