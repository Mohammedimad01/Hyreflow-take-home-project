"""Every query behind the seven answers.

One function per question. Each returns a dict of pandas DataFrames (for charts and
tables) and scalars (for the prose). charts.py and answers.py only read these, so every
number in docs/ANSWERS.md and in the charts traces back to a query in this file, run
against the marts built by dbt.

Conventions used in every query:
  * customer metrics exclude internal / test workspaces (is_internal);
  * speed metrics exclude free repeats (answered from cache in ~1 s, not real work);
  * time windows are fixed dates, never now().
"""
from __future__ import annotations

from decimal import Decimal

import pandas as pd
import psycopg

from pipeline.config import conninfo


def q(conn: psycopg.Connection, sql: str, params=None) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [d.name for d in cur.description]
        rows = cur.fetchall()
    df = pd.DataFrame(rows, columns=cols)
    for c in df.columns:  # numeric -> float for charts; ints stay ints
        if df[c].map(lambda v: isinstance(v, Decimal)).any():
            df[c] = df[c].astype(float)
    return df


def one(conn: psycopg.Connection, sql: str, params=None) -> dict:
    df = q(conn, sql, params)
    assert len(df) == 1, f"expected one row, got {len(df)}"
    return df.iloc[0].to_dict()


# --------------------------------------------------------------------------- Q1
def q1_speed(conn) -> dict:
    """Customers say enrichment is slow. Is it?"""
    overall = one(conn, """
        select
            count(*) as runs,
            count(*) filter (where is_free_repeat) as free_repeats,
            count(*) filter (where not is_free_repeat) as executed,
            count(*) filter (where not is_free_repeat and status = 'stalled') as stalled,
            count(*) filter (where not is_free_repeat and is_requeued) as requeued,
            count(*) filter (where not is_free_repeat and status = 'failed') as failed,
            percentile_cont(0.5) within group (order by total_seconds) filter (where not is_free_repeat) as p50_total,
            percentile_cont(0.9) within group (order by total_seconds) filter (where not is_free_repeat) as p90_total,
            percentile_cont(0.5) within group (order by queue_seconds) filter (where not is_free_repeat) as p50_queue,
            percentile_cont(0.5) within group (order by processing_seconds) filter (where not is_free_repeat) as p50_processing,
            percentile_cont(0.9) within group (order by processing_seconds) filter (where not is_free_repeat) as p90_processing,
            percentile_cont(0.5) within group (order by total_seconds) filter (where is_free_repeat) as p50_free_repeat
        from marts.fct_enrich_runs
        where not is_internal""")

    # the segments the answer is about
    segments = q(conn, """
        with r as (
            select *,
                case
                    when is_requeued then 'Re-queued (worker died)'
                    when not is_weekend and created_hour_utc between 7 and 10 then 'Weekday 07-11 UTC'
                    else 'All other times'
                end as segment
            from marts.fct_enrich_runs
            where not is_internal and not is_free_repeat
        )
        select
            segment,
            count(*) as runs,
            round(100.0 * count(*) / sum(count(*)) over (), 1) as pct_of_runs,
            percentile_cont(0.5) within group (order by queue_seconds) as p50_queue,
            percentile_cont(0.9) within group (order by queue_seconds) as p90_queue,
            percentile_cont(0.5) within group (order by processing_seconds) as p50_processing,
            percentile_cont(0.5) within group (order by total_seconds) as p50_total,
            percentile_cont(0.9) within group (order by total_seconds) as p90_total,
            count(*) filter (where total_seconds < 30) as under_30s,
            count(*) filter (where total_seconds >= 30 and total_seconds < 120) as s30_to_2m,
            count(*) filter (where total_seconds >= 120 and total_seconds < 600) as m2_to_10m,
            count(*) filter (where total_seconds >= 600) as over_10m,
            count(*) filter (where finished_at is null) as never_finished
        from r
        group by segment
        order by case segment when 'All other times' then 1 when 'Weekday 07-11 UTC' then 2 else 3 end""")

    by_hour = q(conn, """
        select
            created_hour_utc as hour,
            case when is_weekend then 'weekend' else 'weekday' end as day_type,
            count(*) as runs,
            percentile_cont(0.5) within group (order by queue_seconds) as p50_queue,
            percentile_cont(0.9) within group (order by queue_seconds) as p90_queue,
            sum(row_count) as rows_requested
        from marts.fct_enrich_runs
        where not is_internal and not is_free_repeat and not is_requeued
        group by 1, 2
        order by 2, 1""")

    by_month = q(conn, """
        select
            to_char(created_month, 'YYYY-MM') as month,
            percentile_cont(0.5) within group (order by processing_seconds) as p50_processing,
            percentile_cont(0.9) within group (order by processing_seconds) as p90_processing,
            percentile_cont(0.5) within group (order by processing_seconds) filter (where not wants_phone) as p50_processing_no_phone,
            percentile_cont(0.5) within group (order by processing_seconds) filter (where wants_phone) as p50_processing_phone
        from marts.fct_enrich_runs
        where not is_internal and not is_free_repeat and not is_requeued
        group by 1 order by 1""")

    # weekday morning demand vs the hours just after it
    load = one(conn, """
        select
            avg(rows_requested) filter (where hour between 7 and 10) as rows_per_hour_peak,
            avg(rows_requested) filter (where hour between 11 and 14) as rows_per_hour_after,
            avg(p50_queue) filter (where hour between 7 and 10) as p50_queue_peak_hours,
            avg(p50_queue) filter (where hour between 11 and 14) as p50_queue_after_hours
        from (
            select created_hour_utc as hour, sum(row_count) as rows_requested,
                   percentile_cont(0.5) within group (order by queue_seconds) as p50_queue
            from marts.fct_enrich_runs
            where not is_internal and not is_free_repeat and not is_requeued and not is_weekend
            group by 1
        ) h""")
    weekend_peak = one(conn, """
        select percentile_cont(0.5) within group (order by queue_seconds) as p50_queue
        from marts.fct_enrich_runs
        where not is_internal and not is_free_repeat and not is_requeued
          and is_weekend and created_hour_utc between 7 and 10""")
    requeue = one(conn, """
        select percentile_cont(0.5) within group (order by queue_seconds / requeue_count) as queue_seconds_per_requeue
        from marts.fct_enrich_runs where not is_internal and not is_free_repeat and is_requeued""")
    skew = one(conn, """
        select count(*) as runs, min(extract(epoch from started_at - created_at)) as worst_seconds
        from marts.fct_enrich_runs where has_clock_skew""")
    # Cross-check of processing time: the runs' own timestamps vs the calls laid end to end.
    # Large runs finish well within their summed call latency, so calls run in parallel and
    # call timestamps cannot measure duration (P17); durations come from the runs table.
    calls_vs_runs = one(conn, """
        with c as (select run_id, sum(latency_ms) / 1000.0 as call_seconds from marts.fct_provider_calls group by 1)
        select
            percentile_cont(0.5) within group (order by r.processing_seconds) as p50_processing_runs,
            percentile_cont(0.5) within group (order by c.call_seconds) as p50_summed_call_latency,
            percentile_cont(0.5) within group (order by r.processing_seconds / nullif(c.call_seconds, 0))
                filter (where r.row_count >= 30) as p50_ratio_large_runs
        from marts.fct_enrich_runs r join c using (run_id)
        where r.finished_at is not null and not r.is_internal""")
    return dict(overall=overall, segments=segments, by_hour=by_hour, by_month=by_month,
                load=load, weekend_peak=weekend_peak, requeue=requeue, skew=skew, calls_vs_runs=calls_vs_runs)


# --------------------------------------------------------------------------- Q2
def q2_quota(conn) -> dict:
    """Who is eating our provider quota, and are we going to run out?"""
    forecast = q(conn, "select * from marts.agg_quota_forecast order by provider")
    eaters = q(conn, """
        select workspace_id, workspace_name, is_internal, sum(quota_calls) as quota_calls,
               round(100.0 * sum(quota_calls) / sum(sum(quota_calls)) over (), 1) as pct
        from marts.agg_quota_by_workspace
        where month = date '2026-11-01'
        group by 1, 2, 3
        order by quota_calls desc, workspace_id""")
    eaters_e = q(conn, """
        select workspace_id, workspace_name, is_internal, quota_calls, pct_of_provider_month as pct
        from marts.agg_quota_by_workspace
        where month = date '2026-11-01' and provider = 'provider_e'
        order by quota_calls desc, workspace_id""")
    growth = q(conn, """
        select to_char(month, 'YYYY-MM') as month, sum(quota_calls) as quota_calls,
               sum(quota_calls) filter (where workspace_id = 'ws_014') as ws014_calls
        from marts.agg_quota_by_workspace group by 1 order by 1""")
    internal = one(conn, """
        select sum(quota_calls) filter (where is_internal) as internal_calls,
               round(100.0 * sum(quota_calls) filter (where is_internal) / sum(quota_calls), 1) as internal_pct
        from marts.agg_quota_by_workspace where month = date '2026-11-01'""")
    rate_limited = one(conn, """
        select count(*) filter (where is_rate_limited) as calls_429,
               min(called_at) filter (where is_rate_limited)::date as first_429
        from marts.fct_provider_calls""")
    dupes = one(conn, "select rows_affected as duplicate_lines from audit.audit_data_problems where problem_id = 'P15'")
    return dict(forecast=forecast, eaters=eaters, eaters_e=eaters_e, growth=growth,
                internal=internal, rate_limited=rate_limited, dupes=dupes)


# --------------------------------------------------------------------------- Q3
def q3_margin(conn) -> dict:
    """Are we losing money on any customers? (Sep - Nov 2026, the months with usage data)"""
    by_status = q(conn, """
        with m as (
            select workspace_id, sum(revenue_usd) as revenue, sum(provider_cost_usd) as cost,
                   sum(gross_margin_usd) as margin
            from marts.fct_workspace_monthly where has_usage_data group by 1
        )
        select d.customer_status, count(*) as workspaces,
               count(*) filter (where m.margin < 0) as losing_money,
               sum(m.revenue) as revenue, sum(m.cost) as cost, sum(m.margin) as margin,
               coalesce(sum(m.margin) filter (where m.margin < 0), 0) as loss_usd,
               min(m.margin) as worst_margin
        from m join marts.dim_workspaces d using (workspace_id)
        group by 1 order by 1""")
    by_plan_field = q(conn, """
        select r.billing_plan_at_run as plan, c.field, count(*) as calls,
               sum(c.cost_usd) as cost_usd, sum(c.credits) as credits,
               sum(c.credits * r.usd_per_credit) as revenue_usd,
               sum(c.credits * r.usd_per_credit) - sum(c.cost_usd) as margin_usd,
               count(*) filter (where c.outcome = 'hit') as hits
        from marts.fct_provider_calls c
        join marts.fct_enrich_runs r using (run_id)
        where c.key_type = 'managed' and not r.is_internal
        group by 1, 2 order by 2, 1""")
    phone_unit = one(conn, """
        select
            sum(c.cost_usd) / nullif(count(*) filter (where c.outcome = 'hit'), 0) as cost_per_phone_hit,
            min(c.called_at)::date as phone_launch,
            count(distinct r.workspace_id) filter (where r.billing_plan_at_run = 'scale') as scale_workspaces_using_phone,
            100.0 * count(*) filter (where c.provider = 'provider_e' and c.outcome = 'miss')
                / nullif(count(*) filter (where c.provider = 'provider_e'), 0) as provider_e_miss_pct
        from marts.fct_provider_calls c join marts.fct_enrich_runs r using (run_id)
        where c.field = 'phone' and c.key_type = 'managed' and not r.is_internal""")
    plans = q(conn, "select plan, usd_per_credit from staging.stg_plans order by usd_per_credit desc")
    ws014 = q(conn, """
        select to_char(month, 'YYYY-MM') as month, subscription_revenue_usd, credit_revenue_usd,
               revenue_usd, provider_cost_usd, gross_margin_usd, quota_calls
        from marts.fct_workspace_monthly where workspace_id = 'ws_014' and has_usage_data order by month""")
    top_cost = q(conn, """
        select d.workspace_id, d.workspace_name, d.current_plan, sum(m.revenue_usd) as revenue,
               sum(m.provider_cost_usd) as cost, sum(m.gross_margin_usd) as margin,
               round(100.0 * sum(m.provider_cost_usd) / nullif(sum(m.revenue_usd), 0), 1) as cost_pct_of_revenue
        from marts.fct_workspace_monthly m join marts.dim_workspaces d using (workspace_id)
        where m.has_usage_data and d.customer_status = 'paying'
        group by 1, 2, 3 order by cost desc, 1 limit 10""")
    return dict(by_status=by_status, by_plan_field=by_plan_field, phone_unit=phone_unit,
                plans=plans, ws014=ws014, top_cost=top_cost)


# --------------------------------------------------------------------------- Q4
def q4_growth(conn) -> dict:
    """Are we growing? I need something for investors."""
    mrr = q(conn, """
        select to_char(month, 'YYYY-MM') as month, closing_mrr_usd as mrr, closing_arr_usd as arr,
               paying_workspaces, new_paying_workspaces, churned_workspaces, new_mrr_usd,
               expansion_mrr_usd, churned_mrr_usd
        from marts.agg_mrr_movements order by month""")
    signups = q(conn, """
        select to_char(signup_month, 'YYYY-MM') as month, count(*) as signups,
               count(*) filter (where has_ever_paid) as signups_that_paid
        from marts.dim_workspaces where not is_internal group by 1 order by 1""")
    weekly = q(conn, """
        with cohort as (
            select workspace_id,
                   case customer_status when 'paying' then 'Paying at 30 Nov'
                                        when 'churned' then 'Cancelled in Nov'
                                        else 'Free' end as cohort
            from marts.dim_workspaces where not is_internal
        )
        select date_trunc('week', r.created_at)::date as week, c.cohort, count(*) as runs
        from marts.fct_enrich_runs r join cohort c using (workspace_id)
        where not r.is_free_repeat and r.created_at < timestamptz '2026-11-30'
        group by 1, 2 order by 1, 2""")
    usage = q(conn, """
        select to_char(created_month, 'YYYY-MM') as month,
               count(*) filter (where not is_free_repeat) as runs_executed,
               count(distinct workspace_id) filter (where not is_free_repeat) as active_workspaces,
               sum(row_count) filter (where status = 'succeeded' and not is_free_repeat) as rows_enriched
        from marts.fct_enrich_runs where not is_internal group by 1 order by 1""")
    churn = one(conn, """
        select count(*) as cancellations, min(ended_at)::date as first_cancel, max(ended_at)::date as last_cancel,
               count(*) filter (where ended_at < timestamptz '2026-11-01') as cancellations_before_nov,
               sum(monthly_value_usd) as cancelled_mrr
        from staging.stg_subscriptions where end_reason = 'cancelled'""")
    churned_weekly = one(conn, """
        select avg(runs) as avg_weekly_runs_before, min(runs) as min_weekly_runs_before, max(runs) as max_weekly_runs_before
        from (
            select date_trunc('week', r.created_at) as week, count(*) as runs
            from marts.fct_enrich_runs r join marts.dim_workspaces d using (workspace_id)
            where d.customer_status = 'churned' and not r.is_free_repeat
              and r.created_at >= timestamptz '2026-09-07' and r.created_at < timestamptz '2026-11-09'
            group by 1
        ) w""")
    first_sub = one(conn, "select min(started_at)::date as first_subscription from staging.stg_subscriptions")
    # customers still paying on 30 Nov: executed runs per whole month (no partial weeks, no peak-picking)
    retained = one(conn, """
        select count(*) filter (where r.created_month = date '2026-09-01') as runs_sep,
               count(*) filter (where r.created_month = date '2026-11-01') as runs_nov
        from marts.fct_enrich_runs r join marts.dim_workspaces d using (workspace_id)
        where d.customer_status = 'paying' and not r.is_free_repeat""")
    return dict(mrr=mrr, signups=signups, weekly=weekly, usage=usage, churn=churn,
                churned_weekly=churned_weekly, first_sub=first_sub, retained=retained)


# --------------------------------------------------------------------------- Q5
def q5_people(conn) -> dict:
    """How many unique people do we have, and which source should we trust for what?"""
    totals = one(conn, """
        select (select count(*) from marts.person_source_map) as records,
               (select count(*) from marts.dim_people) as people,
               (select count(distinct strong_cluster_key) from intermediate.int_people__strong_clusters) as people_strong_only,
               (select count(*) from intermediate.int_people__name_company_links) as name_company_links""")
    overlap = q(conn, """
        select concat_ws(' + ', case when in_vendor then 'vendor' end, case when in_crm then 'CRM' end,
                         case when in_scraped then 'scraped' end) as found_in,
               count(*) as people
        from marts.dim_people group by 1 order by people desc, found_in""")
    per_source = q(conn, """
        select source, count(*) as records, count(distinct person_id) as people
        from marts.person_source_map group by 1 order by 1""")
    only_here = q(conn, """
        select case when in_vendor then 'vendor' when in_crm then 'crm' else 'scraped' end as source,
               count(*) as people_only_in_this_source
        from marts.dim_people
        where (in_vendor::int + in_crm::int + in_scraped::int) = 1
        group by 1 order by 1""")
    fields = q(conn, "select * from marts.agg_people_sources order by field, source")
    # city agreement among records matched by email / LinkedIn only (city played no part in those matches)
    city_strong = one(conn, """
        select city_agree_pct, record_pairs from audit.audit_name_company_evidence
        where comparison_group like '1 %'""")
    return dict(totals=totals, overlap=overlap, per_source=per_source, only_here=only_here, fields=fields,
                city_strong=city_strong)


# --------------------------------------------------------------------------- Q6
def q6_marketing(conn) -> dict:
    """Which channels bring customers who actually pay, and what does each one cost us?"""
    channels = q(conn, "select * from marts.agg_marketing_channels order by attribution_model, paying_customers desc, channel")
    totals = one(conn, """
        select sum(spend_usd) as spend_usd, min(spend_date) as first_day, max(spend_date) as last_day,
               sum(spend_usd) filter (where currency = 'AED') as converted_from_aed_usd
        from staging.stg_ad_spend""")
    customers = one(conn, """
        select count(*) as signups, count(*) filter (where has_ever_paid) as paying_customers
        from marts.dim_workspaces where not is_internal""")
    disagree = one(conn, """
        select count(*) filter (where first_touch_channel <> last_touch_channel) as differ,
               count(*) filter (where first_touch_channel <> last_touch_channel
                                  and last_touch_channel = 'google_ads') as last_is_google
        from marts.dim_workspaces where not is_internal""")
    return dict(channels=channels, totals=totals, customers=customers, disagree=disagree)


# --------------------------------------------------------------------------- Q7
def q7_mrr(conn) -> dict:
    """What's our MRR, how is it moving, and where are we leaking revenue?"""
    movements = q(conn, "select *, to_char(month, 'YYYY-MM') as month_label from marts.agg_mrr_movements order by month")
    leaks = q(conn, """
        select leak_type, count(*) as workspaces, sum(amount_usd) as amount_usd, sum(items) as items
        from marts.fct_revenue_leaks group by 1 order by amount_usd desc, leak_type""")
    unpaid_now = q(conn, """
        select d.workspace_id, d.workspace_name, d.current_plan, d.current_mrr_usd, l.amount_usd as unpaid_invoices_usd,
               l.items as failed_invoices
        from marts.dim_workspaces d
        join marts.fct_revenue_leaks l using (workspace_id)
        where l.leak_type = 'unpaid_invoice_active_sub'
        order by l.amount_usd desc, d.workspace_id""")
    after_cancel = one(conn, """
        select count(*) as runs, count(distinct workspace_id) as workspaces, sum(provider_cost_usd) as cost_usd,
               sum(credits_charged) as credits_charged
        from marts.fct_enrich_runs where is_after_cancellation""")
    stuck = one(conn, """
        select count(*) as runs, sum(credits_reserved) as credits
        from marts.fct_enrich_runs where has_open_reservation""")
    plan_label = one(conn, """
        select count(*) as workspaces from marts.dim_workspaces
        where customer_status = 'churned' and plan_label_in_app <> 'free'""")
    overcharge = one(conn, """
        select count(*) filter (where credits_overcharged > 0) as runs, sum(credits_overcharged) as credits,
               sum(credits_owed_back) as credits_owed_back,
               min(created_date) filter (where credits_overcharged > 0) as first_day,
               max(created_date) filter (where credits_overcharged > 0) as last_day
        from marts.fct_enrich_runs""")
    voids = one(conn, "select count(*) as void_invoices from staging.stg_invoices where is_void")
    return dict(movements=movements, leaks=leaks, unpaid_now=unpaid_now, after_cancel=after_cancel,
                stuck=stuck, plan_label=plan_label, overcharge=overcharge, voids=voids)


def run_all() -> dict:
    with psycopg.connect(conninfo()) as conn:
        return {
            "q1": q1_speed(conn), "q2": q2_quota(conn), "q3": q3_margin(conn), "q4": q4_growth(conn),
            "q5": q5_people(conn), "q6": q6_marketing(conn), "q7": q7_mrr(conn),
        }
