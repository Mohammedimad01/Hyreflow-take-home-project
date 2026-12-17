-- A workspace can only be on one paid plan at a time, so "plan at time t" is well defined.
select a.subscription_id, b.subscription_id as overlaps_with
from {{ ref('int_subscription_periods') }} as a
join {{ ref('int_subscription_periods') }} as b
    on b.workspace_id = a.workspace_id
    and b.subscription_id > a.subscription_id
    and a.valid_from < b.valid_to
    and b.valid_from < a.valid_to
