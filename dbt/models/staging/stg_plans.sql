-- Grain: one row per plan (raw/plans.csv).
select
    plan,
    usd_per_credit::numeric(10, 4) as usd_per_credit
from {{ source('raw', 'plans') }}
