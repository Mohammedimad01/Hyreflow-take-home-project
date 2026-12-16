-- One row per raw file: rows the loader read from disk (manifest) vs rows now in
-- the raw table. tests/assert_raw_load_complete.sql fails the build on any gap.
{%- set raw_tables = ['workspaces', 'workspace_plan_history', 'users', 'plans', 'provider_quotas',
    'enrich_runs', 'credit_ledger', 'product_events', 'provider_calls', 'signup_attribution',
    'ad_spend', 'subscriptions', 'invoices', 'vendor_people', 'crm_contacts', 'scraped_profiles'] %}

with in_db as (
    {% for t in raw_tables -%}
    select '{{ t }}' as table_name, _source_file as source_file, count(*) as rows_in_db
    from {{ source('raw', t) }}
    group by _source_file
    {% if not loop.last %}union all{% endif %}
    {% endfor %}
)

select
    m.table_name,
    m.source_file,
    m.rows_loaded,
    coalesce(d.rows_in_db, 0) as rows_in_db,
    m.sha256
from {{ source('raw', '_load_manifest') }} as m
left join in_db as d using (table_name, source_file)
order by m.source_file
