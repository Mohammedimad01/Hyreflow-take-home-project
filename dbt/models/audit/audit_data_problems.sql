-- One row per data problem in docs/DATA_PROBLEMS.md: how many raw rows it affects,
-- computed here in SQL (independently of the Python profiler), and where the fix lives.
-- scripts/check_problem_counts.py compares these counts with the profiler's.
{%- set S = 'dbt/models/staging/' -%}
{%- set I = 'dbt/models/intermediate/' %}

with
ws as (select * from {{ source('raw', 'workspaces') }}),
runs as (select * from {{ source('raw', 'enrich_runs') }}),
calls_raw as (select line::jsonb as j, _source_file from {{ source('raw', 'provider_calls') }}),
srun as (select * from {{ ref('stg_enrich_runs') }}),
attr as (select * from {{ source('raw', 'signup_attribution') }}),
crm as (select * from {{ source('raw', 'crm_contacts') }}),
vendor as (select line::jsonb as j from {{ source('raw', 'vendor_people') }}),
scraped as (select * from {{ source('raw', 'scraped_profiles') }}),
active_subs as (
    select distinct workspace_id from {{ ref('stg_subscriptions') }}
    where ended_at is null or ended_at >= timestamptz '{{ var("data_end_utc") }}'
),
problems (problem_id, rows_affected, detail, fixed_in) as (
    select 'P01', (select count(*) from ws where byok not in ('true', 'false', '')), null, '{{ S }}stg_workspaces.sql'
    union all select 'P02', (select count(*) from ws where byok = ''), null, '{{ I }}int_workspaces.sql'
    union all select 'P03', (select count(*) from {{ ref('int_workspaces') }} w
                             where plan_label <> 'free' and not is_internal
                               and workspace_id not in (select workspace_id from active_subs)),
                     null, '{{ S }}stg_subscriptions.sql (plan comes from billing; stg_workspaces.plan_label is a label only)'
    union all select 'P04', (select count(*) from {{ ref('internal_workspaces') }}), null, 'dbt/seeds/internal_workspaces.csv, {{ I }}int_workspaces.sql'
    union all select 'P05', (select count(*) from {{ source('raw', 'workspace_plan_history') }} where effective_from !~ 'Z$'), null, 'dbt/macros/cleaning.sql (to_utc), {{ S }}stg_workspace_plan_history.sql'
    union all select 'P06', (select count(*) from runs where status not in ('succeeded', 'failed', 'cancelled', 'running')), null, '{{ S }}stg_enrich_runs.sql'
    union all select 'P07', (select count(*) from srun where status = 'stalled'), null, '{{ S }}stg_enrich_runs.sql'
    union all select 'P08', (select count(*) from srun where has_clock_skew), null, '{{ S }}stg_enrich_runs.sql'
    union all select 'P09', (select count(*) from srun where is_requeued), null, '{{ S }}stg_enrich_runs.sql'
    union all select 'P10', (select count(*) from {{ ref('int_run_free_repeats') }} where is_free_repeat), null, '{{ I }}int_run_free_repeats.sql'
    union all select 'P11', (select count(*) from runs where exists (
                                select 1 from jsonb_array_elements_text(request_json::jsonb -> 'filters' -> 'locations') l
                                where l in ('LDN', 'NYC', 'New York City', 'DXB', 'dubai', 'BLR', 'Bangalore', 'München', 'remote', 'Anywhere'))),
                     null, 'not fixed: not used by any answer (documented)'
    union all select 'P12', (select count(*) from calls_raw),
                     (select count(*) filter (where j ? 'id') || ' v1 + ' || count(*) filter (where not j ? 'id') || ' v2' from calls_raw),
                     '{{ S }}stg_provider_calls.sql'
    union all select 'P13', (select count(*) from calls_raw where j ->> 'provider' <> lower(j ->> 'provider')), null, '{{ S }}stg_provider_calls.sql'
    union all select 'P14', (select count(*) from calls_raw where j ? 'vendor_cost_cents'), null, '{{ S }}stg_provider_calls.sql'
    union all select 'P15', (select count(*) from calls_raw) - (select count(*) from {{ ref('stg_provider_calls') }}), null, '{{ S }}stg_provider_calls.sql'
    union all select 'P16', (select count(*) from calls_raw where not j ? 'id' and j -> 'outcome' = 'null'::jsonb), null, '{{ S }}stg_provider_calls.sql'
    union all select 'P17', (select count(*) from {{ ref('stg_provider_calls') }} c join srun r using (run_id) where c.called_at > r.finished_at),
                     null, 'no data fix: calls run in parallel, so durations come from enrich_runs (pipeline/analysis.py cross-check)'
    union all select 'P18', (select count(*) from {{ ref('int_run_credits') }} where has_open_reservation),
                     (select sum(credits_reserved) || ' credits held' from {{ ref('int_run_credits') }} where has_open_reservation),
                     '{{ I }}int_run_credits.sql'
    union all select 'P19', (select count(*) from {{ ref('int_run_credits') }} where credits_overcharged > 0),
                     (select sum(credits_overcharged) || ' credits over-charged, ' || sum(credits_owed_back) || ' still owed back' from {{ ref('int_run_credits') }}),
                     '{{ I }}int_run_credits.sql'
    union all select 'P20', (select count(*) from {{ ref('stg_credit_ledger') }} where kind = 'refund'), null, '{{ I }}int_run_credits.sql'
    union all select 'P21', (select count(*) from {{ ref('stg_product_events') }} where source_utc_offset <> '+00:00'), null, '{{ S }}stg_product_events.sql'
    union all select 'P22', (select count(*) from srun r where not exists (
                                select 1 from {{ ref('stg_product_events') }} e where e.event_name = 'enrich_run'
                                and e.user_id = r.user_id and date_trunc('second', e.event_at) = date_trunc('second', r.created_at))),
                     'runs with no enrich_run event', 'not fixed: enrich_runs is the source of truth for activity (documented)'
    union all select 'P23', (select count(*) from {{ ref('stg_invoices') }} where is_void), null, '{{ S }}stg_invoices.sql'
    union all select 'P24', (select count(*) from {{ ref('stg_invoices') }} where status = 'failed'), null, '{{ S }}stg_invoices.sql'
    union all select 'P25', (select count(*) from {{ ref('stg_invoices') }} where status = 'refunded'), null, '{{ S }}stg_invoices.sql'
    union all select 'P26', (select count(*) from {{ ref('stg_subscriptions') }} where billing_period = 'annual'), null, '{{ S }}stg_subscriptions.sql'
    union all select 'P27', (select count(*) from (select first_utm_source s from attr union all select last_utm_source from attr) x
                             where s not in ('', 'google', 'linkedin', 'meta', 'newsletter')),
                     'first + last touch values', 'dbt/seeds/utm_sources.csv, {{ S }}stg_signup_attribution.sql'
    union all select 'P28', (select count(*) from (select first_utm_medium m from attr union all select last_utm_medium from attr) x
                             where m not in ('', 'cpc', 'paid_social', 'email')),
                     'first + last touch values', '{{ S }}stg_signup_attribution.sql'
    union all select 'P29', (select count(*) from (select first_utm_campaign c from attr union all select last_utm_campaign from attr) x
                             where c <> replace(lower(c), '-', '_')),
                     'first + last touch values', '{{ S }}stg_signup_attribution.sql'
    union all select 'P30', (select count(*) from attr where first_utm_source = ''), null, 'dbt/seeds/referrer_channels.csv, {{ S }}stg_signup_attribution.sql'
    union all select 'P31', (select count(*) from {{ ref('stg_ad_spend') }} where currency <> 'USD'), null, 'dbt/seeds/currency_rates.csv, {{ S }}stg_ad_spend.sql'
    union all select 'P32', (select count(*) from attr where workspace_id in (select workspace_id from {{ ref('internal_workspaces') }})), null, '{{ I }}int_workspaces.sql (is_internal)'
    union all select 'P33', (select count(*) from {{ ref('stg_vendor_people') }} where email_count > 1), null, '{{ S }}stg_vendor_people_emails.sql'
    union all select 'P34', (select count(*) - count(distinct linkedin_slug) from {{ ref('stg_vendor_people') }} where linkedin_slug is not null),
                     (select (count(*) - count(distinct email)) || ' records sharing an email' from {{ ref('stg_vendor_people_emails') }}),
                     '{{ I }}people/int_people__strong_clusters.sql'
    union all select 'P35', (select count(*) from vendor where j ->> 'linkedin_url' is not null) + (select count(*) from scraped),
                     ((select count(*) from vendor where j ->> 'linkedin_url' ~ '/in/[^/?]*[A-Z]')
                      + (select count(*) from scraped where profile_url ~ '/in/[^/?]*[A-Z]')) || ' upper-case',
                     'dbt/macros/cleaning.sql (linkedin_slug)'
    union all select 'P36', (select count(*) from vendor where j -> 'linkedin_url' = 'null'::jsonb),
                     (select count(*) || ' missing location' from vendor where j -> 'location' = 'null'::jsonb), 'dbt/models/marts/people/dim_people.sql (survivorship fills from other sources)'
    union all select 'P37', (select count(*) from crm where email <> lower(email)),
                     (select count(*) || ' with whitespace' from crm where email <> trim(email)), '{{ S }}stg_crm_contacts.sql'
    union all select 'P38', (select count(*) from crm where lower(trim(phone)) in ('', 'n/a', 'null', '-', 'none')), null, 'dbt/macros/cleaning.sql (clean_text), {{ S }}stg_crm_contacts.sql'
    union all select 'P39', (select count(*) from crm where lower(trim(phone)) not in ('', 'n/a', 'null', '-', 'none')), null, 'dbt/macros/cleaning.sql (phone_e164), {{ S }}stg_crm_contacts.sql'
    union all select 'P40', (select count(*) from crm where lower(trim(city)) in ('', 'n/a', 'null', '-', 'none')),
                     (select count(*) filter (where lower(trim(title)) in ('', 'n/a', 'null', '-', 'none')) || ' title / '
                           || count(*) filter (where lower(trim(company)) in ('', 'n/a', 'null', '-', 'none')) || ' company' from crm),
                     'dbt/macros/cleaning.sql (clean_text), {{ S }}stg_crm_contacts.sql'
    union all select 'P41', (select count(*) from crm where trim(first_name) = '' and last_name like '%,%'), null, '{{ S }}stg_crm_contacts.sql'
    union all select 'P42', (select count(*) from (
                                select j ->> 'location' c from vendor where j ->> 'location' is not null
                                union all select city from crm where lower(trim(city)) not in ('', 'n/a', 'null', '-', 'none')
                                union all select location from scraped) x
                             where c not in ('Abu Dhabi', 'Riyadh', 'London', 'Berlin', 'Munich', 'Bangalore', 'Dubai')),
                     null, 'dbt/seeds/city_aliases.csv, dbt/macros/cleaning.sql (city_key)'
    union all select 'P43', (select count(*) from {{ ref('stg_scraped_profiles') }} where company is not null),
                     (select count(*) || ' title only' from {{ ref('stg_scraped_profiles') }} where company is null), '{{ S }}stg_scraped_profiles.sql'
    union all select 'P44', (select count(*) from (select j -> 'job' ->> 'title' t from vendor union all select title from crm) x
                             where t in ('PM', 'EM', 'AE', 'Mktg Manager', 'Data Eng.', 'SWE')),
                     'vendor + CRM', 'dbt/seeds/title_aliases.csv'
    union all select 'P45', (select count(*) - count(distinct email) from {{ ref('stg_crm_contacts') }}), null, '{{ I }}people/int_people__strong_clusters.sql'
    union all select 'P46', (select count(*) from (
                                select name_key, lower(company) as company from (
                                    select name_key, company, linkedin_slug from {{ ref('stg_vendor_people') }}
                                    union all
                                    select name_key, company, linkedin_slug from {{ ref('stg_scraped_profiles') }}) p
                                where company is not null
                                group by 1, 2
                                having count(distinct linkedin_slug) >= 2) x),
                     'name + company keys holding 2+ different LinkedIn slugs', '{{ I }}people/int_people__name_company_candidates.sql (guarded; name is never a primary key)'
)

select problem_id, rows_affected, detail, fixed_in
from problems
order by problem_id
