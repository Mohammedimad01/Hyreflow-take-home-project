-- Every reservation is settled: reserved = charged + released, except open
-- reservations on stalled runs (P18). Also: BYOK runs never touch the ledger.
select c.run_id, c.credits_reserved, c.credits_charged, c.credits_released, r.status, w.is_byok
from {{ ref('int_run_credits') }} as c
join {{ ref('stg_enrich_runs') }} as r using (run_id)
join {{ ref('int_workspaces') }} as w on w.workspace_id = r.workspace_id
where (not c.has_open_reservation and c.credits_reserved <> c.credits_charged + c.credits_released)
   or (c.has_open_reservation and r.status <> 'stalled')
   or (w.is_byok and c.credits_reserved > 0)
