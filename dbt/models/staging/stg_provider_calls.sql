-- Grain: one row per provider call (raw/provider_calls/*.jsonl), duplicates removed.
with lines as (
    select line::jsonb as j, _source_file, _row_number
    from {{ source('raw', 'provider_calls') }}
),

unified as (
    -- P12: two JSON schemas. v1 (files up to 2026-10-19) and v2 (from 2026-10-20) carry
    -- the same facts under different keys; coalesce maps both onto one set of columns.
    select
        case when j ? 'id' then 'v1' else 'v2' end as schema_version,
        coalesce(j ->> 'call_id', j ->> 'id') as call_id,
        coalesce(j ->> 'run_id', j ->> 'run') as run_id,
        coalesce(j ->> 'workspace_id', j ->> 'ws') as workspace_id,
        -- P13: v1 writes PROVIDER_C, quotas and v2 write provider_c
        lower(j ->> 'provider') as provider,
        j ->> 'field' as field,
        -- P12: v1 = epoch milliseconds (exact integer arithmetic, no float rounding), v2 = ISO text
        case
            when j ? 'ts' then timestamptz 'epoch' + (j ->> 'ts')::bigint * interval '1 millisecond'
            else (j ->> 'called_at')::timestamptz
        end as called_at,
        coalesce(j ->> 'latency_ms', j ->> 'latency')::integer as latency_ms,
        coalesce(j ->> 'http_status', j ->> 'status')::integer as http_status,
        -- P16: v2 leaves outcome null on error responses where v1 wrote 'error'
        coalesce(j ->> 'outcome', j ->> 'result', 'error') as outcome,
        coalesce(j ->> 'key_type', j ->> 'key') as key_type,
        coalesce(j ->> 'credits_charged', j ->> 'credits')::integer as credits,
        -- P14: v2 reports cost in cents
        case
            when j ? 'vendor_cost_cents' then (j ->> 'vendor_cost_cents')::numeric / 100
            else (j ->> 'cost_usd')::numeric
        end as cost_usd,
        _source_file,
        _row_number
    from lines
),

deduplicated as (
    -- P15: 2,159 calls are written twice (adjacent lines, identical content; the test
    -- assert_duplicate_calls_identical proves no copy differs). Keep the first copy.
    select
        *,
        row_number() over (partition by call_id order by _source_file, _row_number) as copy_number
    from unified
)

select
    call_id,
    run_id,
    workspace_id,
    provider,
    field,
    called_at,
    latency_ms,
    http_status,
    outcome,
    key_type,
    credits,
    cost_usd,
    -- DATA.md: every call with OUR keys that returns HTTP 200 counts toward the monthly
    -- quota, hit or miss. BYOK calls and errors (429, 503) do not.
    key_type = 'managed' and http_status = 200 as counts_toward_quota,
    http_status = 429 as is_rate_limited,
    schema_version,
    _source_file as source_file,
    _row_number as source_line
from deduplicated
where copy_number = 1
