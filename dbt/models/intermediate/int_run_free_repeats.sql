-- Grain: one row per run. Flags free repeats (P10).
--
-- DATA.md: "If a workspace repeats an identical request within 15 minutes of the last time
-- we actually ran it, we return that result for free and make no provider calls. Free
-- repeats don't restart the 15 minutes."
--
-- That is sequential (whether run N is free depends on which earlier run was the last one
-- actually executed), so a plain window function cannot express it. A recursive CTE walks
-- each (workspace, fingerprint) chain in created_at order, carrying the anchor = the last
-- executed run:
--   * within the window of the anchor -> free repeat, anchor unchanged
--   * otherwise                       -> executed, becomes the new anchor
-- Ties on created_at are broken by run_id, so the walk is deterministic.
-- Verified: reproduces the 1,288 runs with zero provider calls exactly
-- (test assert_free_repeats_make_no_calls).
with recursive chain as (
    select
        run_id,
        workspace_id,
        fingerprint,
        created_at,
        row_number() over (partition by workspace_id, fingerprint order by created_at, run_id) as seq
    from {{ ref('stg_enrich_runs') }}
),

walk as (
    select
        run_id, workspace_id, fingerprint, seq, created_at,
        false as is_free_repeat,
        run_id as anchor_run_id,
        created_at as anchor_created_at
    from chain
    where seq = 1

    union all

    select
        c.run_id, c.workspace_id, c.fingerprint, c.seq, c.created_at,
        x.within_window,
        case when x.within_window then w.anchor_run_id else c.run_id end,
        case when x.within_window then w.anchor_created_at else c.created_at end
    from walk as w
    join chain as c
        on c.workspace_id = w.workspace_id
        and c.fingerprint = w.fingerprint
        and c.seq = w.seq + 1
    cross join lateral (
        select c.created_at - w.anchor_created_at
               <= interval '{{ var("free_repeat_window_minutes") }} minutes' as within_window
    ) as x
)

select
    run_id,
    is_free_repeat,
    -- the executed run whose result a free repeat was served from (itself if executed)
    anchor_run_id as served_from_run_id
from walk
