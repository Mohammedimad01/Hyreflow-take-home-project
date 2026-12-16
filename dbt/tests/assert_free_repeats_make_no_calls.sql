-- P10: the free-repeat rule must agree with what actually happened. A run is a free
-- repeat exactly when it made no provider calls and has no credit-ledger entries.
select f.run_id, f.is_free_repeat, c.provider_calls, c.credits_reserved
from {{ ref('int_run_free_repeats') }} as f
join {{ ref('int_run_credits') }} as c using (run_id)
where f.is_free_repeat <> (c.provider_calls = 0)
   or (f.is_free_repeat and c.credits_reserved > 0)
