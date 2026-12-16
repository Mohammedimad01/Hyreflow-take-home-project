-- Grain: one row per user (raw/users.csv).
select
    user_id,
    workspace_id,
    lower(trim(email)) as email,
    {{ to_utc('created_at') }} as created_at
from {{ source('raw', 'users') }}
