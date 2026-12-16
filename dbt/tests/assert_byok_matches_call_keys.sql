-- P01/P02: a BYOK workspace's calls use its own keys, everyone else's use ours.
-- Checks every workspace, including the five whose byok was inferred.
select w.workspace_id, w.is_byok, c.key_type, count(*) as calls
from {{ ref('int_workspaces') }} as w
join {{ ref('stg_provider_calls') }} as c using (workspace_id)
where c.key_type <> case when w.is_byok then 'byok' else 'managed' end
group by 1, 2, 3
