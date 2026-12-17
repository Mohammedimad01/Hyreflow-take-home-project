-- Grain: one row per calendar month in the reporting window (May - Nov 2026).
-- Fixed by project vars, never by now(), so outputs don't depend on the build date.
select
    m::date as month_start,
    (m + interval '1 month')::date as next_month_start,
    -- MRR and plan are measured at the last instant of the month
    (m + interval '1 month')::timestamptz - interval '1 microsecond' as month_end_ts,
    extract(day from (m + interval '1 month') - m)::integer as days_in_month,
    to_char(m, 'YYYY-MM') as month_label
from generate_series(
    date '{{ var("report_start_month") }}',
    (timestamptz '{{ var("data_end_utc") }}' - interval '1 day')::date,
    interval '1 month'
) as m
