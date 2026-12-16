-- Grain: one row per invoice (raw/billing/invoices.csv). Void invoices are kept but flagged.
select
    i.invoice_id,
    i.workspace_id,
    i.subscription_id,
    {{ to_utc('i.issued_at') }} as issued_at,
    {{ to_utc('i.period_start') }} as period_start,
    {{ to_utc('i.period_end') }} as period_end,
    i.amount::numeric(12, 2) as amount,
    i.currency,
    -- every invoice is USD today; converting anyway keeps this correct if that changes
    round(i.amount::numeric / fx.units_per_usd, 2) as amount_usd,
    i.status,
    -- P23: a void re-issue duplicates its original's period; excluded everywhere downstream
    i.status = 'void' as is_void,
    -- P24/P25: only paid invoices are collected cash (failed and refunded are not)
    i.status = 'paid' as is_collected
from {{ source('raw', 'invoices') }} as i
left join {{ ref('currency_rates') }} as fx on fx.currency = i.currency
