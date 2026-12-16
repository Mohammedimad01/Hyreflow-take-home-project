-- P21: proof that converting product-event offsets gives true UTC. At least 99% of
-- enrich_run events must line up with a run (same user, same second). With the offset
-- ignored only ~5% would. Returns a row (= failure) if the match rate drops below 99%.
with matched as (
    select count(*) filter (where r.run_id is not null)::numeric / count(*) as match_rate
    from {{ ref('stg_product_events') }} as e
    left join {{ ref('stg_enrich_runs') }} as r
        on r.user_id = e.user_id
        and date_trunc('second', r.created_at) = date_trunc('second', e.event_at)
    where e.event_name = 'enrich_run'
)
select * from matched where match_rate < 0.99
