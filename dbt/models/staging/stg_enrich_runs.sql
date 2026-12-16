-- Grain: one row per enrichment request (raw/enrich_runs.csv).
with src as (
    select
        run_id,
        workspace_id,
        user_id,
        source,
        {{ to_utc('created_at') }} as created_at,
        {{ to_utc('started_at') }} as started_at,
        {{ to_utc('finished_at') }} as finished_at,
        {{ to_utc('heartbeat_at') }} as heartbeat_at,
        status,
        attempt::integer as attempt,
        requeue_count::integer as requeue_count,
        row_count::integer as row_count,
        request_json::jsonb as request,
        fingerprint
    from {{ source('raw', 'enrich_runs') }}
)

select
    run_id,
    workspace_id,
    user_id,
    source as run_source,
    created_at,
    started_at,
    finished_at,
    heartbeat_at,
    status as status_raw,
    case
        -- P07: never finished and the worker has been silent for longer than any live
        -- worker would be at the end of the data -> dead worker, never re-queued
        when finished_at is null
             and heartbeat_at < timestamptz '{{ var("data_end_utc") }}'
                                - interval '{{ var("stalled_after_minutes") }} minutes'
            then 'stalled'
        when finished_at is null then 'running'
        -- P06: 11 spellings -> 3 terminal states
        when lower(status) in ('succeeded', 'success') then 'succeeded'
        when lower(status) in ('failed', 'error') then 'failed'
        when lower(status) in ('cancelled', 'canceled') then 'cancelled'
    end as status,
    attempt,
    requeue_count,
    -- P09: started_at is the start of the FINAL attempt, so a re-queued run's queue
    -- time includes the time lost on dead workers. Flag it so it can be split out.
    requeue_count > 0 as is_requeued,
    row_count,
    request ->> 'tool' as tool,
    array(select jsonb_array_elements_text(request -> 'fields')) as fields_requested,
    request -> 'fields' ? 'email' as wants_email,
    request -> 'fields' ? 'linkedin' as wants_linkedin,
    request -> 'fields' ? 'phone' as wants_phone,
    request -> 'fields' ? 'company' as wants_company,
    fingerprint,
    -- P11: request filters (LDN/London, AE/Account Executive, ...) are kept raw; not needed downstream
    request as request_json,
    -- P08: 117 runs start up to 5 s before they were created (clock skew between hosts):
    -- queue time is clamped at 0, raw timestamps are kept.
    started_at < created_at as has_clock_skew,
    greatest({{ seconds_between('created_at', 'started_at') }}, 0) as queue_seconds,
    {{ seconds_between('started_at', 'finished_at') }} as processing_seconds,
    -- customer-perceived wait = queue + processing (consistent with the clamp above)
    greatest({{ seconds_between('created_at', 'started_at') }}, 0)
        + {{ seconds_between('started_at', 'finished_at') }} as total_seconds
from src
