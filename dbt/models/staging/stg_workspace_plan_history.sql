-- Grain: one row per plan change (raw/workspace_plan_history.csv).
-- Note P03: cancellations are never recorded here, so this is upgrade history, not
-- "what plan were they paying for". Billing is the source of truth for that.
with src as (
    select
        workspace_id,
        plan,
        effective_from as effective_from_raw,
        -- P05: two formats; the zone-less one is UTC (to_utc handles both)
        {{ to_utc('effective_from') }} as effective_from
    from {{ source('raw', 'workspace_plan_history') }}
)

select
    workspace_id,
    plan,
    effective_from,
    lead(effective_from) over (partition by workspace_id order by effective_from) as effective_to,
    effective_from_raw
from src
