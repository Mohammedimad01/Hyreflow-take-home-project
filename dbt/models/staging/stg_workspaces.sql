-- Grain: one row per workspace (raw/workspaces.csv).
select
    workspace_id,
    trim(name) as workspace_name,
    -- P03: this "current plan" is never updated on cancellation. Kept as a label only;
    -- the plan a workspace pays for on any date comes from billing (stg_subscriptions).
    plan as plan_label,
    byok as byok_raw,
    -- P01: byok in 8 spellings -> boolean.
    -- P02: blank stays null here; int_workspaces infers it from the provider calls' key_type.
    case
        when lower(trim(byok)) in ('1', 'true', 'yes') then true
        when lower(trim(byok)) in ('0', 'false', 'no') then false
    end as byok,
    {{ to_utc('created_at') }} as created_at
from {{ source('raw', 'workspaces') }}
