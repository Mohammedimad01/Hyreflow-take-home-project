-- Grain: one row per pair of strong clusters linked by the guarded name + company rule.
-- The rule, its guards and its evidence are documented in int_people__name_company_candidates.
-- Switch off with: dbt build --vars '{people_name_company_fallback: false}'
select distinct cluster_a, cluster_b, name_key, company_key
from {{ ref('int_people__name_company_candidates') }}
where is_linked
