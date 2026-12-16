-- Grain: one row per product-analytics event (raw/product_events.csv).
-- P22: this feed is lossy (300 runs have no enrich_run event); use enrich_runs for activity.
select
    event_id,
    workspace_id,
    nullif(user_id, '') as user_id,
    event as event_name,
    -- P21: local time with an offset (+05:30, -05:00, ...). Casting applies the offset,
    -- giving the true UTC instant. Verified: 9,246 of 9,283 enrich_run events then match
    -- their run to the second; reading the wall-clock time as UTC matches only 508.
    {{ to_utc('at') }} as event_at,
    substring("at" from '([+-][0-9]{2}:[0-9]{2})$') as source_utc_offset,
    "at" as event_at_raw
from {{ source('raw', 'product_events') }}
