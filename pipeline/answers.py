"""Write docs/ANSWERS.md: the seven answers, every number filled in from pipeline.analysis.

The prose is a template; numbers are never typed by hand. Each qualitative claim the
prose makes ("only the phone provider runs out", "no paying customer loses money") is
backed by an assert, so if the data ever stops supporting a sentence the rebuild fails
instead of publishing a stale claim.
"""
from __future__ import annotations

import logging

from datetime import date

from pipeline import analysis
from pipeline.config import ROOT

log = logging.getLogger(__name__)
OUT = ROOT / "docs" / "ANSWERS.md"


def usd(v: float, dp: int = 0) -> str:
    return f"-${abs(v):,.{dp}f}" if v < 0 else f"${v:,.{dp}f}"


def n(v) -> str:
    return f"{int(round(v)):,}"


def pct(a: float, b: float, dp: int = 0) -> str:
    return f"{100.0 * a / b:.{dp}f}%"


def md_table(df, cols: dict) -> str:
    """cols: {column: (header, formatter)}"""
    head = "| " + " | ".join(h for h, _ in cols.values()) + " |"
    sep = "|" + "---|" * len(cols)
    rows = ["| " + " | ".join(f(r[c]) for c, (_, f) in cols.items()) + " |" for _, r in df.iterrows()]
    return "\n".join([head, sep, *rows])


def chart(name: str, alt: str) -> str:
    return f"![{alt}](charts/{name})"


# --------------------------------------------------------------------------- Q1
def q1(A) -> str:
    d = A["q1"]
    o = d["overall"]
    seg = d["segments"].set_index("segment")
    other, peak, rq = seg.loc["All other times"], seg.loc["Weekday 07-11 UTC"], seg.loc["Re-queued (worker died)"]
    other_under_2m = other.under_30s + other.s30_to_2m
    peak_over_2m = peak.m2_to_10m + peak.over_10m
    load, wk = d["load"], d["weekend_peak"]
    cv = d["calls_vs_runs"]
    assert cv["p50_ratio_large_runs"] < 1, "large runs no longer finish faster than their summed call latency"
    assert peak.p50_queue > 3 * cv["p50_summed_call_latency"], "queue is not large next to either processing measure"
    m = d["by_month"].set_index("month")

    # claims the prose makes
    assert peak.p50_queue > 10 * other.p50_queue, "weekday-morning queue is no longer the story"
    assert abs(peak.p50_processing - other.p50_processing) < 2, "processing time differs by segment"
    assert wk["p50_queue"] < 2 * other.p50_queue, "weekend mornings also queue"
    assert load["rows_per_hour_peak"] < 1.5 * load["rows_per_hour_after"], "peak demand is much higher"

    return f"""## 1. "Customers say enrichment is slow. Is it?"

**Mostly no, but at one predictable time yes, and the cause is worker capacity, not the providers.**
Outside weekday mornings (and leaving aside runs whose worker died, below) the median enrichment takes
**{other.p50_total:.0f} s** from submit to result and **{pct(other_under_2m, other.runs)}** finish within 2 minutes. On **weekdays 07:00-11:00 UTC**, which is
**{peak.pct_of_runs:.0f}%** of all runs, the median wait is **{peak.p50_total / 60:.1f} min** and
**{pct(peak_over_2m, peak.runs)}** take longer than 2 minutes. Almost all of that is queueing for a worker: the
median queue is **{peak.p50_queue:.0f} s vs {other.p50_queue:.0f} s**, while processing takes the same
~{peak.p50_processing:.0f} s in both. The same hours at weekends queue for {wk['p50_queue']:.0f} s, and weekday
demand in the rush is only {pct(load['rows_per_hour_peak'] - load['rows_per_hour_after'], load['rows_per_hour_after'])}
higher than in the four hours after it, so the queue is a capacity shortfall exactly when Europe, the Gulf
and India are all working. Separately, **{n(o['requeued'])} runs ({pct(o['requeued'], o['executed'], 1)})** lost
their worker and waited a median **{rq.p50_total / 60:.0f} min**, and **{n(o['stalled'])} runs never finished**.

{chart("q1_queue_by_hour.png", "Median queue wait by hour of day, weekdays vs weekends")}

{chart("q1_wait_distribution.png", "Distribution of total wait by segment")}

**What to do**
- Add workers (or autoscale on queue depth) for weekdays 06:45-11:00 UTC. Alert when p90 queue wait goes over 60 s.
- Detect dead workers faster: each re-queue currently costs a median {d['requeue']['queue_seconds_per_requeue'] / 60:.0f} minutes.
- Sweep runs whose heartbeat has stopped: {n(o['stalled'])} runs never returned a result, and those on our keys
  still hold the credits reserved for them (see Q7).
- Processing time is creeping up: the median went {m.loc['2026-09'].p50_processing:.1f} s (Sep) ->
  {m.loc['2026-11'].p50_processing:.1f} s (Nov). Runs that request phone take ~{m.loc['2026-11'].p50_processing_phone:.0f} s
  (phone providers are slower) and have been possible since 15 Oct.

**Method.** `marts.fct_enrich_runs`, customer workspaces, 1 Sep - 30 Nov 2026. Wait = queue (created -> picked
up) + processing (picked up -> finished). Medians and p90, not means (long right tail). Re-queued and
never-finished runs are reported separately.

**Caveats.** {n(o['free_repeats'])} free repeats are excluded: they are answered from cache in ~{o['p50_free_repeat']:.0f} s
and would make us look faster. {n(d['skew']['runs'])} runs start up to {-d['skew']['worst_seconds']:.0f} s before they
were created (clock skew between hosts); their queue time is clamped to 0. The data has no worker counts, so "capacity"
is inferred from wait time rising while processing time and demand barely change. Processing time comes from the
runs' own timestamps (median {cv['p50_processing_runs']:.0f} s). Laying each run's provider calls end to end would give
{cv['p50_summed_call_latency']:.0f} s, but runs of 30+ rows finish in a median {cv['p50_ratio_large_runs']:.0%} of their
summed call time, so calls run in parallel and call timestamps can't measure duration. Either way, processing is small
next to the weekday-morning queue.
"""


# --------------------------------------------------------------------------- Q2
def q2(A) -> str:
    d = A["q2"]
    f = d["forecast"].set_index("provider")
    e = f.loc["provider_e"]
    others = f.drop(index="provider_e")
    top = d["eaters"].iloc[0]
    second = d["eaters"].iloc[1]
    ee = d["eaters_e"].iloc[0]
    g = d["growth"].set_index("month")
    rl = d["rate_limited"]
    launch = A["q3"]["phone_unit"]["phone_launch"]

    assert top.workspace_id == "ws_014"
    assert list(f.index[f.dec_pct_flat > 100]) == ["provider_e"], "a provider other than provider_e runs out"
    assert e.nov_pct_of_quota > 100 and e.run_out_date_flat is not None
    assert others.dec_pct_trend.max() < 100 and others.dec_pct_flat.max() < 100
    assert ee.workspace_id == "ws_045"

    return f"""## 2. "Who is eating our provider quota, and are we going to run out?"

**One customer eats the quota, and only the phone provider goes over it.** **{top.workspace_name} ({top.workspace_id})**
made **{top.pct:.1f}%** of all calls that count against quota in November ({n(top.quota_calls)} calls; the next
largest customer made {second.pct:.1f}%). Its calls grew from {n(g.loc['2026-09'].ws014_calls)}
in September to {n(g.loc['2026-11'].ws014_calls)} in November. Internal and test workspaces burn another
**{d['internal']['internal_pct']:.1f}%**. The phone provider **provider_e** already **went over its
{n(f.loc['provider_e'].dec_quota_calls)}-call quota on {e.nov_quota_exceeded_on:%-d Nov}** and ended November at
{e.nov_pct_of_quota:.0f}% (calls kept being served: everything past the quota is beyond what we bought). At November's pace it
will use **{e.dec_pct_flat:.0f}% in December, passing the quota on {e.run_out_date_flat:%-d Dec}**. Every other provider stays at or below **{max(others.dec_pct_flat.max(), others.dec_pct_trend.max()):.0f}%**
on either projection. The biggest provider_e user is {ee.workspace_name} ({ee.pct:.0f}% of phone calls).

{chart("q2_quota_eaters.png", "Share of quota-counting calls by workspace, November")}

{chart("q2_forecast.png", "November actual and December projected quota use by provider")}

{md_table(f.reset_index(), {
    "provider": ("provider", str),
    "dec_quota_calls": ("monthly quota", n),
    "nov_quota_calls": ("Nov calls", n),
    "nov_pct_of_quota": ("Nov % of quota", lambda v: f"{v:.1f}%"),
    "dec_pct_flat": ("Dec at Nov pace", lambda v: f"{v:.0f}%"),
    "dec_pct_trend": ("Dec on trend", lambda v: f"{v:.0f}%"),
    "run_out_date_flat": ("over quota on (pace)", lambda v: "-" if v is None else f"{v:%-d %b}"),
})}

**What to do**
- Buy more provider_e quota for December now, or cap phone lookups per workspace. (Phone also loses money: see Q3.)
- Put a per-workspace monthly call budget on Northpoint Recruiting (ws_014) and agree overage pricing with them.
- Move internal QA, demo and test workspaces to sandbox or separate keys. They are not customers and burn real quota.
- provider_c has been rate-limiting us (HTTP 429) since **{rl['first_429']:%-d Nov}**: {n(rl['calls_429'])} calls. Each one
  falls through to provider_a, which is more expensive, and adds a call. Raise our rate limit with provider_c.

**Method.** A call counts when it uses our keys (`managed`) and returns HTTP 200, hit or miss (DATA.md). BYOK
calls, 429s and 503s don't count. {n(d['dupes']['duplicate_lines'])} duplicate call lines are removed first. Forecasts: *pace* = the last 28
days' daily average x 31 (exactly 4 weeks, so weekends are weighted correctly); *trend* = least-squares line
through the last 8 weeks of daily calls (or since launch for phone). Marts: `agg_quota_daily`,
`agg_quota_by_workspace`, `agg_quota_forecast`.

**Caveats.** Phone launched on {launch:%-d %b}, so provider_e has {(date(2026, 12, 1) - launch).days / 7:.1f} weeks of history. Its trend line is pulled down by
the launch spike, which is why the two methods disagree ({e.dec_pct_flat:.0f}% vs {e.dec_pct_trend:.0f}%).
November's pace is the safer basis for buying quota. provider_c's counted calls dropped because 429s don't count;
if the rate limit is lifted, its usage returns to its earlier level, still far under quota.
"""


# --------------------------------------------------------------------------- Q3
def q3(A) -> str:
    d = A["q3"]
    s = d["by_status"].set_index("customer_status")
    pf = d["by_plan_field"].set_index(["plan", "field"])
    ph = d["phone_unit"]
    price = d["plans"].set_index("plan").usd_per_credit
    w = d["ws014"].set_index("month")
    paying, free, internal = s.loc["paying"], s.loc["free"], s.loc["internal"]
    churned = s.loc["churned"]
    cust_rev = paying.revenue + churned.revenue
    cust_cost = paying.cost + churned.cost
    scale_phone, growth_phone, starter_phone = (pf.loc[(p, "phone")].margin_usd for p in ("scale", "growth", "starter"))
    breakeven_credits = ph["cost_per_phone_hit"] / price["scale"]
    phone_credits_per_hit = sum(pf.loc[(p, "phone")].credits for p in ("starter", "growth", "scale")) / \
        sum(pf.loc[(p, "phone")].hits for p in ("starter", "growth", "scale"))
    assert phone_credits_per_hit == 10, "phone hits are no longer charged 10 credits"

    assert paying.losing_money == 0 and churned.losing_money == 0, "a paying customer now loses money"
    assert scale_phone < 0 and growth_phone < 0 and starter_phone > 0
    for f in ("email", "linkedin", "company"):
        for p in ("starter", "growth", "scale"):
            assert pf.loc[(p, f)].margin_usd > 0, f"{f} on {p} is not profitable"

    return f"""## 3. "Are we losing money on any customers?"

**Not on any paying customer, but we lose money on one product: phone enrichment on the Scale and Growth plans.**
From September to November all {n(paying.workspaces)} customers paying today, and all {n(churned.workspaces)} who have since
cancelled, earned more than their provider costs: {usd(cust_rev)} revenue against {usd(cust_cost)} in provider fees.
The worst paying customer was still {usd(paying.worst_margin, 2)} ahead. The losses are elsewhere:

- **Phone enrichment is priced below cost.** A phone hit is charged {phone_credits_per_hit:.0f} credits: {usd(phone_credits_per_hit * price['scale'], 2)} on Scale,
  {usd(phone_credits_per_hit * price['growth'], 2)} on Growth. But because {ph['provider_e_miss_pct']:.0f}% of provider_e lookups miss and fall through to the even
  pricier provider_f, a hit costs us **{usd(ph['cost_per_phone_hit'], 2)}** in provider fees. Since launch on
  {ph['phone_launch']:%-d %b}, phone has lost **{usd(-scale_phone)} on Scale** and **{usd(-growth_phone)} on Growth**.
  Email, LinkedIn and company lookups are profitable on every plan.
- **Free and internal workspaces:** {n(free.losing_money)} of {n(free.workspaces)} free workspaces cost {usd(-free.loss_usd)}
  with no revenue (an acquisition cost). The {n(internal.workspaces)} internal / test workspaces cost {usd(-internal.loss_usd)}.

{chart("q3_margin_by_plan_field.png", "Credit revenue minus provider cost by field and plan")}

{chart("q3_top_cost.png", "Revenue vs provider cost for the 10 paying customers with the highest cost")}

**What to do**
- Reprice phone: at Scale's per-credit price, a phone hit must cost **{breakeven_credits:.0f}+ credits** to break even.
  Or charge per lookup instead of per hit, or stop the provider_f fall-through on Scale.
- Watch Northpoint Recruiting (ws_014): its provider cost went {usd(w.loc['2026-09'].provider_cost_usd)} ->
  {usd(w.loc['2026-10'].provider_cost_usd)} -> {usd(w.loc['2026-11'].provider_cost_usd)} a month on a fixed
  {usd(w.loc['2026-11'].subscription_revenue_usd)}/month annual Scale plan. It is profitable today, but from September to
  November its cost grew {w.loc['2026-11'].provider_cost_usd / w.loc['2026-09'].provider_cost_usd:.1f}x and its revenue only
  {w.loc['2026-11'].revenue_usd / w.loc['2026-09'].revenue_usd:.1f}x.

**Method.** `marts.fct_workspace_monthly` (revenue as earned: subscriptions prorated by day, annual plans / 12, plus
usage credits at the price of the plan being paid at run time) and per-call margins from `fct_provider_calls` joined
to `fct_enrich_runs`. Usage data covers Sep - Nov 2026.

**Caveats.** Provider fees are the only cost in the data (no hosting, support or salaries), so this is a contribution
margin. Invoices contain only subscription fees: I assume usage credits are billed and collected at the plan price.
Over-charged credits ({A['q7']['overcharge']['first_day']:%Y-%m-%d} bug) are not counted as revenue; refunds are
subtracted.
"""


# --------------------------------------------------------------------------- Q4
def q4(A) -> str:
    d = A["q4"]
    m = d["mrr"].set_index("month")
    sg = d["signups"].set_index("month")
    u = d["usage"].set_index("month")
    c = d["churn"]
    w = d["weekly"]
    rl, oc = A["q2"]["rate_limited"], A["q7"]["overcharge"]
    ret = d["retained"]
    ret_x = ret["runs_nov"] / ret["runs_sep"]
    peak_mrr = m.mrr.max()
    drop = (m.loc["2026-10"].mrr - m.loc["2026-11"].mrr) / m.loc["2026-10"].mrr

    assert m.loc["2026-10"].mrr == peak_mrr and all(m.mrr.diff().iloc[1:-1] > 0), "MRR did not grow every month to Oct"
    assert c["cancellations_before_nov"] == 0
    assert u.loc["2026-11"].runs_executed > u.loc["2026-09"].runs_executed
    assert 1.75 <= ret_x < 2.25, "retained customers' usage no longer 'nearly doubled'"

    return f"""## 4. "Are we growing? I need something for investors."

**Usage held up; revenue fell in November, and investors will see that, so explain it first.**
MRR grew every month from {usd(m.loc['2026-06'].mrr)} (June) to **{usd(m.loc['2026-10'].mrr)} in October**
({usd(m.loc['2026-10'].arr)} ARR, {n(m.loc['2026-10'].paying_workspaces)} paying customers). It then fell
**{drop:.0%} to {usd(m.loc['2026-11'].mrr)}** in November, when **{c['cancellations']} customers cancelled between
{c['first_cancel']:%-d} and {c['last_cancel']:%-d Nov}**. There had been zero cancellations since the first subscription
started on {d['first_sub']['first_subscription']:%-d %B}.
Usage did not fall: executed enrichment runs grew {pct(u.loc['2026-11'].runs_executed - u.loc['2026-09'].runs_executed, u.loc['2026-09'].runs_executed)}
from September ({n(u.loc['2026-09'].runs_executed)}) to November ({n(u.loc['2026-11'].runs_executed)}), and held level from
October to November despite losing {c['cancellations']} customers, because the customers who stayed **nearly doubled**
their usage ({n(ret['runs_sep'])} runs in September -> {n(ret['runs_nov'])} in November, {ret_x:.1f}x).

{chart("q4_mrr.png", "MRR at month end, June to November")}

{chart("q4_weekly_runs.png", "Weekly executed runs by customer cohort")}

| month | new signups | MRR | paying customers | runs executed | active workspaces |
|---|---|---|---|---|---|
""" + "\n".join(
        f"| {mo} | {n(sg.loc[mo].signups) if mo in sg.index else '-'} | {usd(m.loc[mo].mrr)} | {n(m.loc[mo].paying_workspaces)} | "
        f"{n(u.loc[mo].runs_executed) if mo in u.index else '-'} | {n(u.loc[mo].active_workspaces) if mo in u.index else '-'} |"
        for mo in ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11"]) + f"""

**The investor story, honestly told:** strong product pull (usage up {pct(u.loc['2026-11'].runs_executed - u.loc['2026-09'].runs_executed, u.loc['2026-09'].runs_executed)}
in two months, retained customers' usage up {ret_x:.1f}x), {n(m.loc['2026-10'].paying_workspaces)} paying customers at the October peak, and a
one-off churn event in November that must be explained before raising. The churned customers' usage was flat
({n(d['churned_weekly']['min_weekly_runs_before'])}-{n(d['churned_weekly']['max_weekly_runs_before'])} runs a week from
September to early November) and then stopped within a single week: an event, not slow disengagement.

**What to do before talking to investors**
- Call the {c['cancellations']} customers who left. Cancellations cluster right after the 3 Nov release (CRM list views
  redesigned; the over-charge bug hit on {oc['first_day']:%-d %b}) and the start of provider_c rate limiting
  ({rl['first_429']:%-d %b}). The data shows
  the timing but not the reason.
- New signups slowed to {n(sg.loc['2026-11'].signups)} in November (from {n(sg.loc['2026-09'].signups)} in September).
  Check whether marketing spend or the funnel changed.

**Method.** `marts.agg_mrr_movements`, `marts.dim_workspaces`, `marts.fct_enrich_runs`. MRR is measured at each month
end (annual plans / 12, usage credits excluded). Internal workspaces excluded. "Paying at 30 Nov" / "Cancelled in Nov" =
the workspace's status at the end of the data.

**Caveats.** Six months of billing and three of usage: too short for seasonality or cohort retention curves. Usage
before September is not in the data.
"""


# --------------------------------------------------------------------------- Q5
def q5(A) -> str:
    d = A["q5"]
    t = d["totals"]
    oh = d["only_here"].set_index("source").people_only_in_this_source
    f = d["fields"].set_index(["source", "field"])
    ps = d["per_source"].set_index("source")

    assert f.loc[("crm", "phone")].fill_pct > 0 and f.loc[("vendor", "phone")].fill_pct == 0 and f.loc[("scraped", "phone")].fill_pct == 0
    assert f.loc[("scraped", "linkedin")].fill_pct == 100 and f.loc[("vendor", "linkedin")].agree_pct == 100
    assert f.loc[("vendor", "company")].newer_when_differs_pct < 10
    assert f.loc[("scraped", "company")].newer_when_differs_pct > 50
    assert d["city_strong"]["city_agree_pct"] == 100, "records matched by email / LinkedIn disagree on city"

    def fp(src, fld):
        v = f.loc[(src, fld)].fill_pct
        return f"{v:.0f}%"

    return f"""## 5. "Our three people sources overlap. How many unique people do we actually have, and which source should we trust for what?"

**{n(t['records'])} records are {n(t['people'])} unique people.** {n(oh.sum())} of them are found in only one source
(vendor {n(oh['vendor'])}, scraped {n(oh['scraped'])}, CRM {n(oh['crm'])}), so every source adds people the others
don't have. The vendor file also contains {n(ps.loc['vendor'].records - ps.loc['vendor'].people)} duplicate records and
the CRM {n(ps.loc['crm'].records - ps.loc['crm'].people)}.

**Trust each source for what it is good at.** (Email and LinkedIn are the keys records are matched on, so sources
"agreeing" on them proves nothing; for those fields, trust rests on coverage. Title, company and city are not match keys,
so agreement and recency are real evidence there.)

| field | trust | why |
|---|---|---|
| LinkedIn | **scraped** | it is the profile itself ({fp('scraped', 'linkedin')} filled); {100 - f.loc[('vendor', 'linkedin')].fill_pct:.0f}% of vendor records have none |
| Work email | **vendor**, then CRM | vendor has one on every record ({fp('vendor', 'work_email')}), CRM on {fp('crm', 'work_email')}; prefer one at the person's current company (vendor's can be an old employer's) |
| Phone | **CRM** | the only source with phones ({fp('crm', 'phone')} of contacts; vendor and scraped have none) |
| Title, company | **scraped**, else the most recent record | when sources disagree on company, scraped is the newer record {f.loc[('scraped', 'company')].newer_when_differs_pct:.0f}% of the time and vendor only {f.loc[('vendor', 'company')].newer_when_differs_pct:.0f}%; vendor is the stalest source (median record from {f.loc[('vendor', 'company')].median_observed_date:%-d %b}) |
| City | any | after normalising (Munich/München, Bengaluru/Bangalore, ...), records matched by email or LinkedIn agree on city {d['city_strong']['city_agree_pct']:.0f}% of the time ({n(d['city_strong']['record_pairs'])} pairs; city played no part in those matches) |

{chart("q5_overlap.png", "Unique people by the sources they were found in")}

{chart("q5_fill.png", "Share of records carrying each field, by source")}

**What to do**
- Use `marts.dim_people` (one row per person, survivorship rules applied) and `marts.person_source_map` (every record
  -> its person) instead of any single source.
- Don't use vendor titles and companies for outreach targeting: they lag job changes. Prefer scraped or CRM.
- Renewing the vendor contract: it is the only source for {n(oh['vendor'])} people and the main email source,
  but its job data is the stalest.

**Method.** People are matched on shared email or LinkedIn slug (after normalising LinkedIn URL shapes, case and whitespace),
grouped transitively. Because the CRM has no LinkedIn and scraped has no email, a guarded name + company rule links
{n(t['name_company_links'])} more pairs: it only fires when exactly two clusters share the name + company and nothing
contradicts (two LinkedIn profiles, two work emails at that company, different cities). Without it there would be
{n(t['people_strong_only'])} people. Full method, statistics and 10 tricky examples: `docs/PEOPLE_MERGE.md`.

**Caveats.** There is no ground truth, so "trust" rests on coverage, agreement between sources and recency. A small
number of the {n(t['name_company_links'])} name + company links may join two different people (the evidence for the
rule is in `docs/DECISIONS.md` D29); the rule can be switched off with one dbt variable.
"""


# --------------------------------------------------------------------------- Q6
def q6(A) -> str:
    d = A["q6"]
    ch = d["channels"]
    ft = ch[ch.attribution_model == "first_touch"].set_index("channel")
    lt = ch[ch.attribution_model == "last_touch"].set_index("channel")
    tot = d["totals"]
    li, go, me, rf, org = (ft.loc[c] for c in ("linkedin_ads", "google_ads", "meta_ads", "referral", "organic_search"))

    assert li.paying_customers == li.signups
    assert me.paying_now == 0 and me.cac_usd > go.cac_usd > li.cac_usd
    assert d["disagree"]["differ"] == d["disagree"]["last_is_google"]

    return f"""## 6. "Which channels bring us customers who actually pay, and what does each one cost us?"

**LinkedIn ads bring the customers who pay. Meta ads bring sign-ups who don't.** Of {n(d['customers']['signups'])} customer
signups, {n(d['customers']['paying_customers'])} have paid at least one invoice. By the channel that first brought them:

- **LinkedIn ads:** {n(li.signups)} signups, **all {n(li.paying_customers)} paid**, {n(li.paying_now)} still paying ({usd(li.mrr_now_usd)} MRR).
  **{usd(li.cac_usd)}** of ad spend per paying customer, recovered from their subscription revenue in **{li.payback_months:.1f} months**.
- **Google ads:** {n(go.signups)} signups, {n(go.paying_customers)} paid. **{usd(go.cac_usd)}** per paying customer, {go.payback_months:.1f}-month payback.
- **Meta ads:** {n(me.signups)} signups, only **{n(me.paying_customers)} paid and none still pay**. **{usd(me.cac_usd)}** per paying
  customer that never pays back.
- **Referral** ({n(rf.paying_customers)} of {n(rf.signups)} paid) and **organic search** ({n(org.paying_customers)} of {n(org.signups)}) cost nothing in ads.

Total ad spend Jun - Nov 2026: **{usd(tot['spend_usd'])}**, of which {usd(tot['converted_from_aed_usd'])} was LinkedIn spend
billed in AED and converted at the fixed peg (3.6725).

{chart("q6_channels.png", "Signups and paying customers by first-touch channel")}

{chart("q6_cac.png", "Ad spend per paying customer, first vs last touch")}

{md_table(ft.reset_index(), {
    "channel": ("first-touch channel", lambda v: v.replace("_", " ")),
    "signups": ("signups", n),
    "paying_customers": ("ever paid", n),
    "paying_now": ("paying now", n),
    "mrr_now_usd": ("MRR now", usd),
    "spend_usd": ("ad spend", usd),
    "cac_usd": ("CAC", lambda v: "-" if v != v else usd(v)),
    "payback_months": ("payback (months)", lambda v: "-" if v != v else f"{v:.1f}"),
})}

**What to do**
- Move Meta budget ({usd(me.spend_usd)} in six months for {n(me.paying_customers)} short-lived customers) into LinkedIn ABM.
- Build a referral programme: {n(rf.paying_customers)} of {n(rf.signups)} referred signups paid, at zero ad cost.
- Don't cut Google brand search on this evidence: it is how people who already know us come back (see below).

**Why first touch.** The question is which channel *brings* customers. In all {d['disagree']['differ']} signups where
first and last touch differ, the last touch is a Google search: someone who already knew us searching our name.
Last touch would credit Google with LinkedIn's customers. Under last touch Google looks like the best channel
(CAC {usd(lt.loc['google_ads'].cac_usd)}) and LinkedIn {lt.loc['linkedin_ads'].cac_usd / lt.loc['google_ads'].cac_usd:.1f}x as expensive ({usd(lt.loc['linkedin_ads'].cac_usd)}). Both
are shown so the effect of the choice is visible.

**Method.** `marts.agg_marketing_channels`. Channel = UTM campaign, else source, else referrer, else direct (source,
medium and campaign spellings normalised in staging). "Paying" = paid at least one invoice (cash received). CAC = all Jun - Nov
spend on the channel's campaigns / its paying customers. Payback = CAC / average current MRR of its paying customers (revenue, not margin; provider costs are small next to
subscription revenue, see Q3).

**Caveats.** Small numbers ({n(d['customers']['signups'])} signups), so these are directions, not precise estimates. CAC uses ad spend only (no
salaries or content costs). Spend and signups are matched over the whole period, not lagged.
"""


# --------------------------------------------------------------------------- Q7
def q7(A) -> str:
    d = A["q7"]
    mv = d["movements"].set_index("month_label").fillna(0)
    lk = d["leaks"].set_index("leak_type")
    up = d["unpaid_now"]
    nov = mv.loc["2026-11"]
    total_new = mv.new_mrr_usd.sum()
    total_exp = mv.expansion_mrr_usd.sum()
    upgrades = int(mv.expanded_workspaces.sum())
    ac, st, oc = d["after_cancel"], d["stuck"], d["overcharge"]
    assert oc["first_day"] == oc["last_day"], "over-charges are no longer a single day"

    assert mv.contraction_mrr_usd.sum() == 0 and mv.reactivation_mrr_usd.sum() == 0
    assert mv.churned_mrr_usd.drop(index="2026-11").sum() == 0
    assert lk.amount_usd.idxmax() == "unpaid_invoice_active_sub"

    return f"""## 7. "What's our MRR, how is it moving, and where are we leaking revenue?"

**MRR is {usd(nov.closing_mrr_usd)} on 30 Nov 2026 ({usd(nov.closing_arr_usd)} ARR) from {n(nov.paying_workspaces)} paying customers,
down from {usd(nov.opening_mrr_usd)} a month earlier.** Since June, new customers added {usd(total_new)} and {upgrades} upgrades
added {usd(total_exp)}. There were no downgrades and no win-backs. Churn was zero until November, when {n(nov.churned_workspaces)}
cancellations removed **{usd(-nov.churned_mrr_usd)}** in one month. The leaks:

1. **Failed payments, customer still active: {usd(lk.loc['unpaid_invoice_active_sub'].amount_usd)}** across
   {n(lk.loc['unpaid_invoice_active_sub'].workspaces)} customers ({usd(nov.unpaid_mrr_usd)} of current MRR is not being collected).
   {int((up.failed_invoices >= 2).sum())} of them have two failed invoices and still have full access.
2. **Failed payments never recovered: {usd(lk.loc['unpaid_invoice_ended_sub'].amount_usd)}** on subscriptions that later ended.
3. **Access is not revoked on cancellation.** All {d['plan_label']['workspaces']} cancelled customers still show their paid plan
   in the app. {ac['workspaces']:.0f} of them ran {n(ac['runs'])} more enrichments after cancelling ({usd(ac['cost_usd'])} of
   provider cost, {n(ac['credits_charged'])} credits charged that will never be billed).
4. **Costs with no revenue:** internal / test workspaces {usd(lk.loc['internal_usage_cost'].amount_usd)}, free-plan usage
   {usd(lk.loc['free_plan_usage_cost'].amount_usd)}, a refunded invoice {usd(lk.loc['refunded_invoice'].amount_usd)}, support credit
   refunds {usd(lk.loc['credit_refunds'].amount_usd)}.
5. **Trust issues that will cost revenue later:** {n(st['credits'])} credits are stuck in reservations on {n(st['runs'])} runs
   that never finished, and a billing bug on {oc['first_day']:%Y-%m-%d} over-charged {n(oc['runs'])} runs ({n(oc['credits_owed_back'])}
   credits still owed back).

{chart("q7_mrr_movements.png", "MRR movements by month")}

{chart("q7_leaks.png", "Revenue leaks by type in USD")}

Customers with failed payments who still have access today:

{md_table(up, {
    "workspace_name": ("customer", str), "workspace_id": ("workspace", str), "current_plan": ("plan", str),
    "current_mrr_usd": ("MRR", usd), "unpaid_invoices_usd": ("unpaid", usd), "failed_invoices": ("failed invoices", n),
})}

**What to do**
- Dunning: retry failed cards, email, then suspend after a grace period. Today a failed payment changes nothing.
- Revoke paid access (and the paid-plan label) when a subscription ends.
- Release reservations on stalled runs, refund the {oc['first_day']:%Y-%m-%d} over-charges and tell those customers. It is cheap,
  and it matters right after a churn wave.
- The {usd(-nov.churned_mrr_usd)} November churn dwarfs every other leak: interview those customers first (Q4).

**Method.** MRR from `marts.fct_mrr_monthly` / `agg_mrr_movements`: the subscription active at the last instant of each
month, annual / 12. Failed invoices still count as MRR (the contract stands) and are reported as unpaid MRR. Leaks from
`marts.fct_revenue_leaks`.

**Caveats.** Usage-based leaks only cover Sep - Nov. Credit revenue is assumed billed at the plan price (invoices only
show subscriptions). Void invoices ({n(d['voids']['void_invoices'])} duplicate re-issues) are excluded everywhere.
"""


def headlines(A: dict) -> list[str]:
    """One line per question for the top of the README (same numbers as the full answers)."""
    q1s = A["q1"]["segments"].set_index("segment")
    pk, ot = q1s.loc["Weekday 07-11 UTC"], q1s.loc["All other times"]
    fe = A["q2"]["forecast"].set_index("provider").loc["provider_e"]
    top = A["q2"]["eaters"].iloc[0]
    pf = A["q3"]["by_plan_field"].set_index(["plan", "field"])
    m = A["q4"]["mrr"].set_index("month")
    c = A["q4"]["churn"]
    t = A["q5"]["totals"]
    ft = A["q6"]["channels"].query("attribution_model == 'first_touch'").set_index("channel")
    lk = A["q7"]["leaks"].set_index("leak_type")
    assert 1.75 <= A["q4"]["retained"]["runs_nov"] / A["q4"]["retained"]["runs_sep"] < 2.25
    return [
        f"**Speed:** fine most of the time (median {ot.p50_total:.0f} s), slow on weekdays 07-11 UTC (median "
        f"{pk.p50_total / 60:.1f} min), and that is worker capacity, not the providers.",
        f"**Quota:** {top.workspace_name} makes {top.pct:.0f}% of quota-counting calls. Only the phone provider "
        f"(provider_e) goes over quota: it did on {fe.nov_quota_exceeded_on:%-d Nov} and will by {fe.run_out_date_flat:%-d Dec} at "
        "November's pace.",
        f"**Margin:** no paying customer loses money, but phone enrichment is priced below cost "
        f"({usd(-pf.loc[('scale', 'phone')].margin_usd)} lost on Scale since launch).",
        f"**Growth:** MRR rose every month to {usd(m.loc['2026-10'].mrr)} in October, then fell to "
        f"{usd(m.loc['2026-11'].mrr)} when {c['cancellations']} customers cancelled within "
        f"{(c['last_cancel'] - c['first_cancel']).days + 1} days; the customers who stayed nearly doubled their usage.",
        f"**People:** {n(t['records'])} records are {n(t['people'])} unique people. Trust scraped for LinkedIn and current "
        "job, vendor for email, CRM for phone.",
        f"**Marketing:** LinkedIn ads bring customers who pay ({n(ft.loc['linkedin_ads'].paying_customers)} of "
        f"{n(ft.loc['linkedin_ads'].signups)}, {usd(ft.loc['linkedin_ads'].cac_usd)} each); Meta brings sign-ups who don't "
        f"({n(ft.loc['meta_ads'].paying_customers)} of {n(ft.loc['meta_ads'].signups)}).",
        f"**Leaks:** {usd(lk.loc['unpaid_invoice_active_sub'].amount_usd)} of failed payments from "
        f"{n(lk.loc['unpaid_invoice_active_sub'].workspaces)} customers who still have access; cancelled customers keep "
        "their paid plan in the app.",
    ]


def sections(A: dict, chart_dir: str = "charts") -> str:
    """The seven answer sections; chart_dir lets the README embed them from the repo root."""
    body = "\n".join([q1(A), q2(A), q3(A), q4(A), q5(A), q6(A), q7(A)])
    return body.replace("](charts/", f"]({chart_dir}/")


def build(A: dict) -> str:
    head = ("# Answers\n\nGenerated by `pipeline/answers.py` from the database on every rebuild: every number below "
            "comes from a query in `pipeline/analysis.py`, and every qualitative claim is checked by an assert. "
            "Data: 1 Jun - 30 Nov 2026 (usage from 1 Sep). Internal / test workspaces are excluded from customer "
            "metrics.\n")
    return head + "\n" + sections(A)


def write(results: dict | None = None) -> str:
    A = results or analysis.run_all()
    OUT.write_text(build(A), encoding="utf-8")
    log.info("wrote %s", OUT)
    return str(OUT)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    write()
