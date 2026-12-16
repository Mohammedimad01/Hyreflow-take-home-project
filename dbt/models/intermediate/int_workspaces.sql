-- Grain: one row per workspace. Workspace attributes after the fixes that need other sources.
with call_keys as (
    select
        workspace_id,
        bool_or(key_type = 'byok') as has_byok_calls,
        bool_or(key_type = 'managed') as has_managed_calls
    from {{ ref('stg_provider_calls') }}
    group by workspace_id
)

select
    w.workspace_id,
    w.workspace_name,
    w.created_at,
    w.plan_label,
    -- P02: 5 workspaces have a blank byok. Their behaviour answers it: every call they make
    -- uses one kind of key. (Test assert_byok_matches_call_keys checks ALL workspaces.)
    coalesce(
        w.byok,
        case
            when k.has_byok_calls and not k.has_managed_calls then true
            when k.has_managed_calls and not k.has_byok_calls then false
        end
    ) as is_byok,
    case when w.byok is null then 'inferred from provider call key_type' else 'workspaces.csv' end as byok_source,
    -- P04: internal / test workspaces (explicit, reviewed list in seeds/internal_workspaces.csv)
    i.workspace_id is not null as is_internal,
    i.reason as internal_reason
from {{ ref('stg_workspaces') }} as w
left join call_keys as k using (workspace_id)
left join {{ ref('internal_workspaces') }} as i using (workspace_id)
