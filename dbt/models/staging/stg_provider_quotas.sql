-- Grain: one row per provider and calendar month (raw/provider_quotas.csv).
select
    lower(trim(provider)) as provider,
    to_date(month || '-01', 'YYYY-MM-DD') as quota_month,
    monthly_quota_calls::integer as monthly_quota_calls
from {{ source('raw', 'provider_quotas') }}
