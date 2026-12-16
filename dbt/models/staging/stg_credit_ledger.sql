-- Grain: one row per ledger entry (raw/credit_ledger.csv).
-- Reconciliation against provider calls (P18 open reservations, P19 over-charges,
-- P20 refunds) needs both sources, so it lives in int_run_credits.
select
    entry_id,
    workspace_id,
    run_id,
    {{ to_utc('at') }} as entry_at,
    kind,
    credits::integer as credits
from {{ source('raw', 'credit_ledger') }}
