# Hyreflow analytics take-home

An analytics database in Postgres built from `raw/`, a people merge across three sources, and answers to the
seven questions in the brief. One command rebuilds everything from the raw files, and running it twice gives
byte-identical results.

<!-- BEGIN GENERATED: tldr -->
- **Speed:** fine most of the time (median 22 s), slow on weekdays 07-11 UTC (median 3.2 min), and that is worker capacity, not the providers.
- **Quota:** Northpoint Recruiting makes 44% of quota-counting calls. Only the phone provider (provider_e) goes over quota: it did on 27 Nov and will by 29 Dec at November's pace.
- **Margin:** no paying customer loses money, but phone enrichment is priced below cost ($393 lost on Scale since launch).
- **Growth:** MRR rose every month to $13,879 in October, then fell to $9,467 when 16 customers cancelled within 12 days; the customers who stayed nearly doubled their usage.
- **People:** 4,966 records are 2,907 unique people. Trust scraped for LinkedIn and current job, vendor for email, CRM for phone.
- **Marketing:** LinkedIn ads bring customers who pay (17 of 17, $1,370 each); Meta brings sign-ups who don't (2 of 13).
- **Leaks:** $1,292 of failed payments from 5 customers who still have access; cancelled customers keep their paid plan in the app.
<!-- END GENERATED: tldr -->

Blocks marked *generated* in this README are rewritten from the database on every rebuild, so every number
in them comes from a query in the repo (`pipeline/analysis.py`, `dbt/models/audit/`). The hand-written prose
around them contains no data figures.

**Contents:** [Run it](#run-it) · [Architecture](#architecture) · [Data model](#data-model) ·
[Data problems](#data-problems) · [People merge](#people-merge) · [The seven answers](#the-seven-answers) ·
[Production](#how-this-would-run-in-production-at-hyreflow) · [Tests and verification](#tests-and-verification) ·
[Limitations](#limitations-and-next-steps) · [AI assistance](#built-with-ai-assistance)

## Run it

You need Docker with Compose v2. Nothing else: Postgres, Python, dbt and Prefect all run in containers with
pinned versions.

```bash
make rebuild
```

Without `make`:

```bash
docker compose run --rm --build pipeline
```

That one command:

1. builds the pipeline image (Python 3.12, every dependency pinned in `requirements.lock`) and starts Postgres 16
2. drops every schema the pipeline owns, so nothing from an earlier run can survive
3. loads every file in `raw/` verbatim, as text, into the `raw` schema (`raw/` is mounted read-only)
4. runs `dbt build`: all models and all tests, in dependency order; any failing test stops the rebuild
5. writes `docs/PEOPLE_MERGE.md`, the 14 charts in `docs/charts/`, `docs/ANSWERS.md` and the generated
   blocks of this README

It takes about a minute after the first image build. Then explore the database with `make psql`, or any client on
`localhost:5433` (user and password `hyreflow`, database `analytics`).

| command | what it does |
|---|---|
| `make rebuild` | the one command above |
| `make verify` | proves the result is reproducible: rebuild from an empty database, rebuild again, compare every table and generated file (writes `docs/VERIFICATION.md`) |
| `make fingerprint` | row count + checksum of every table |
| `make check-problems` | the profiler (pandas) and the dbt audit (SQL) must agree on every data-problem count |
| `make profile` | re-profile `raw/` -> `docs/PROFILE_REPORT.md`, `docs/DATA_PROBLEMS.md` |
| `make psql` / `make down` / `make clean` | open psql / stop / stop and delete the database volume |

## Architecture

```mermaid
flowchart LR
    subgraph files["raw/ (read-only)"]
        F1["16 CSV / JSONL sources<br/>91 daily provider_calls files"]
    end
    subgraph docker["Docker Compose"]
        subgraph prefect["Prefect flow (pipeline/flow.py)"]
            T1["reset schemas"] --> T2["load raw<br/>(pipeline/load_raw.py)"] --> T3["dbt build<br/>(models + tests)"] --> T4["people report"] --> T5["answers, charts,<br/>README blocks"]
        end
        subgraph pg["Postgres 16"]
            R[("raw<br/>verbatim text")] --> S[("staging<br/>one model per source,<br/>every fix")] --> I[("intermediate<br/>cross-source logic,<br/>people merge")] --> M[("marts<br/>facts, dims,<br/>aggregates")]
            S --> A[("audit<br/>load + problem counts")]
            SE[("seeds<br/>reviewed mappings")] --> S
        end
    end
    F1 --> T2
    T2 --> R
    T3 -.builds.-> S
    M --> T4
    M --> T5
    T5 --> D["docs/ANSWERS.md<br/>docs/charts/*.png<br/>README.md"]
```

- **Load** (`pipeline/load_raw.py`): every file goes into `raw` as text with its file name and line number. The
  loader fails if a file in `raw/` is not accounted for, if a CSV row has the wrong number of fields, or if the rows
  in the database differ from the rows read. Nothing is cleaned here, so the raw data stays visible.
- **dbt** (`dbt/`): staging fixes each source, intermediate holds logic that needs several sources (byok
  inference, free repeats, credit reconciliation, the people merge), marts answer the questions. Small mapping
  tables (cities, titles, UTM channels, FX rate, internal workspaces) are reviewable CSV seeds.
- **Prefect** gives step-level logs and timing and fails loudly, with no server to run (D16 in `docs/DECISIONS.md`).

## Data model

| layer | schema | what is in it |
|---|---|---|
| raw | `raw` | 16 tables, one per source, verbatim text + `_load_manifest` (rows and SHA-256 per file) |
| staging | `staging` | 17 `stg_*` models: one per source (+ a vendor email bridge), typed, normalised, fixed |
| intermediate | `intermediate` | `int_workspaces`, `int_run_free_repeats`, `int_run_credits`, `int_subscription_periods`, `int_months`, and the people merge (`int_people__*`) |
| marts | `marts` | the tables the answers are built from (below) |
| audit | `audit` | load audit, every data-problem count in SQL, name + company evidence |

```mermaid
erDiagram
    dim_workspaces ||--o{ fct_enrich_runs : "runs"
    dim_workspaces ||--o{ fct_mrr_monthly : "month-end MRR"
    dim_workspaces ||--o{ fct_workspace_monthly : "revenue vs cost"
    dim_workspaces ||--o{ fct_revenue_leaks : "leaks"
    fct_enrich_runs ||--o{ fct_provider_calls : "calls"
    fct_provider_calls }o--|| agg_quota_daily : "provider x day"
    dim_people ||--|{ person_source_map : "source records"
```

| mart | grain (one row per) | used for |
|---|---|---|
| `dim_workspaces` | workspace | status, plan, MRR and channel at data end (from billing, not the stale app label) |
| `fct_enrich_runs` | enrichment run | Q1 speed (queue / processing / total), Q3 credits and cost |
| `fct_provider_calls` | provider call (deduplicated) | Q2 quota (`counts_toward_quota`), Q3 cost |
| `agg_quota_daily`, `agg_quota_by_workspace`, `agg_quota_forecast` | provider x day / provider x month x workspace / provider | Q2 |
| `fct_workspace_monthly` | workspace x month | Q3 margin, Q4 activity |
| `fct_mrr_monthly`, `agg_mrr_movements` | workspace x month / month | Q4, Q7 MRR and its bridge |
| `agg_marketing_channels`, `agg_ad_spend_monthly` | attribution model x channel / channel x month | Q6 |
| `dim_people`, `person_source_map`, `agg_people_sources` | person / source record / source x field | Q5 and the brief's people requirement |
| `fct_revenue_leaks` | workspace x leak type | Q7 |

Grain and column definitions are documented in `dbt/models/marts/_marts.yml` and in each model's header.

## Data problems

Found by profiling (`profiling/profile_raw.py` -> `docs/PROFILE_REPORT.md`, `docs/DATA_PROBLEMS.md`) and fixed in
code; `raw/` is never edited. The counts below are recomputed in SQL by `audit.audit_data_problems` and must match the
Python profiler's counts (`make check-problems`). *Rows affected* = rows of the raw file, unless the cell says
otherwise.

<!-- BEGIN GENERATED: problems -->
| # | problem | rows affected | fix | where the fix lives |
|---|---|---|---|---|
| P01 | `byok` written many ways (0/1, true/false, yes/no, any case) | 18 | mapped to a boolean | `dbt/models/staging/stg_workspaces.sql` |
| P02 | `byok` blank | 5 | inferred from the workspace's provider calls (all on our keys -> false); tested for every workspace | `dbt/models/intermediate/int_workspaces.sql` |
| P03 | 'current plan' and plan history never updated on cancellation | 16 | plan on any date taken from subscriptions | `dbt/models/staging/stg_subscriptions.sql` (plan comes from billing; stg_workspaces.plan_label is a label only) |
| P04 | internal / test workspaces mixed in with customers | 3 | explicit seed list -> `is_internal`; out of customer metrics, kept in quota usage | `dbt/seeds/internal_workspaces.csv`, `dbt/models/intermediate/int_workspaces.sql` |
| P05 | plan-history timestamps in two formats, one with no zone | 20 | both parsed; zone-less read as UTC (DATA.md) | `dbt/macros/cleaning.sql` (to_utc), `dbt/models/staging/stg_workspace_plan_history.sql` |
| P06 | run status spelled many ways (success, SUCCEEDED, error, canceled ...) | 1,378 | lower-cased and mapped | `dbt/models/staging/stg_enrich_runs.sql` |
| P07 | runs that never finished: worker dead, never re-queued | 124 | status `stalled`; out of durations, counted as failures | `dbt/models/staging/stg_enrich_runs.sql` |
| P08 | run started a few seconds before it was created (clock skew) | 117 | queue time clamped at 0 | `dbt/models/staging/stg_enrich_runs.sql` |
| P09 | re-queued runs: `started_at` is the last attempt | 392 | flagged and reported separately; wait = queue + processing | `dbt/models/staging/stg_enrich_runs.sql` |
| P10 | free repeats (15-minute cache) not flagged | 1,288 | rule rebuilt in recursive SQL; matches the zero-call runs exactly | `dbt/models/intermediate/int_run_free_repeats.sql` |
| P11 | request filters use aliases (LDN / London ...) | 3,311 | not fixed: no answer uses them | not fixed: not used by any answer (documented) |
| P12 | provider calls in two JSON schemas (switch on 2026-10-20) | 273,169 (120161 v1 + 153008 v2) | both mapped onto one set of columns | `dbt/models/staging/stg_provider_calls.sql` |
| P13 | provider names upper case in older files | 120,161 | lower-cased | `dbt/models/staging/stg_provider_calls.sql` |
| P14 | call cost in cents in newer files | 153,008 | divided by 100 | `dbt/models/staging/stg_provider_calls.sql` |
| P15 | duplicate call lines | 2,159 | deduplicated on `call_id` (copies proven identical; ledger agrees) | `dbt/models/staging/stg_provider_calls.sql` |
| P16 | call outcome null on errors (new schema) | 8,078 | set to `error` | `dbt/models/staging/stg_provider_calls.sql` |
| P17 | call timestamps run past the run's finish | 143,278 | calls run in parallel, so call timestamps can't time a run: durations come from runs (cross-check in Q1) | no data fix: calls run in parallel, so durations come from enrich_runs (`pipeline/analysis.py` cross-check) |
| P18 | credits reserved and never charged or released | 96 (2161 credits held) | flagged as open reservations, never revenue | `dbt/models/intermediate/int_run_credits.sql` |
| P19 | ledger over-charges, all on 2026-11-03 | 32 (105 credits over-charged, 104 still owed back) | billable credits capped at what the calls earned; amount owed back tracked | `dbt/models/intermediate/int_run_credits.sql` |
| P20 | refunds booked days after the charge | 109 | net credits = charged - refunded | `dbt/models/intermediate/int_run_credits.sql` |
| P21 | product-event times in local offsets | 29,137 | converted to UTC (tested: events then line up with their runs) | `dbt/models/staging/stg_product_events.sql` |
| P22 | product-event tracking is lossy | 300 (runs with no enrich_run event) | not fixed: activity comes from runs (documented) | not fixed: enrich_runs is the source of truth for activity (documented) |
| P23 | duplicate invoices (void re-issues) | 3 | void invoices excluded; one invoice per period tested | `dbt/models/staging/stg_invoices.sql` |
| P24 | failed invoices, some on active subscriptions | 10 | flagged; reported as unpaid MRR | `dbt/models/staging/stg_invoices.sql` |
| P25 | refunded invoice | 1 | not counted as cash collected | `dbt/models/staging/stg_invoices.sql` |
| P26 | annual plans billed once upfront | 8 | MRR = price / 12; revenue spread by day | `dbt/models/staging/stg_subscriptions.sql` |
| P27 | UTM source variants (adwords, Google, lnkd, fb ...) | 86 (first + last touch values) | mapped to channels (seed) | `dbt/seeds/utm_sources.csv`, `dbt/models/staging/stg_signup_attribution.sql` |
| P28 | UTM medium variants that contradict the platform | 56 (first + last touch values) | normalised; not used to pick the channel | `dbt/models/staging/stg_signup_attribution.sql` |
| P29 | UTM campaign case / hyphen variants | 18 (first + last touch values) | lower-cased, `-` -> `_` | `dbt/models/staging/stg_signup_attribution.sql` |
| P30 | signups with no UTM | 26 | referrer -> organic search / referral, else direct | `dbt/seeds/referrer_channels.csv`, `dbt/models/staging/stg_signup_attribution.sql` |
| P31 | LinkedIn ad spend in AED (Jun - Sep) | 122 | converted at the fixed 3.6725 peg (seed) | `dbt/seeds/currency_rates.csv`, `dbt/models/staging/stg_ad_spend.sql` |
| P32 | internal workspaces appear as signups | 3 | excluded via `is_internal` | `dbt/models/intermediate/int_workspaces.sql` (is_internal) |
| P33 | vendor records with several emails | 471 | one row per email; every email is a match key | `dbt/models/staging/stg_vendor_people_emails.sql` |
| P34 | duplicate people inside the vendor file | 44 (52 records sharing an email) | merged by shared email / LinkedIn | `dbt/models/intermediate/people/int_people__strong_clusters.sql` |
| P35 | LinkedIn URLs in several shapes, some upper case | 3,564 (671 upper-case) | normalised to one lower-case slug | `dbt/macros/cleaning.sql` (linkedin_slug) |
| P36 | vendor records missing LinkedIn / location | 143 (239 missing location) | filled from other sources by survivorship | `dbt/models/marts/people/dim_people.sql` (survivorship fills from other sources) |
| P37 | CRM emails upper case / trailing spaces | 97 (44 with whitespace) | trimmed and lower-cased | `dbt/models/staging/stg_crm_contacts.sql` |
| P38 | CRM phone placeholders (n/a, null, -) | 511 | set to null | `dbt/macros/cleaning.sql` (clean_text), `dbt/models/staging/stg_crm_contacts.sql` |
| P39 | CRM phones in several formats | 748 | normalised to E.164 (+1...); a test proves none is lost | `dbt/macros/cleaning.sql` (phone_e164), `dbt/models/staging/stg_crm_contacts.sql` |
| P40 | CRM placeholders in city / title / company | 183 (146 title / 67 company) | set to null | `dbt/macros/cleaning.sql` (clean_text), `dbt/models/staging/stg_crm_contacts.sql` |
| P41 | CRM names typed 'LAST, First' | 61 | split and re-cased | `dbt/models/staging/stg_crm_contacts.sql` |
| P42 | city variants (Munchen, Bengaluru, ' Area', ', UK' ...) | 2,028 | mapped to a canonical city (seed) | `dbt/seeds/city_aliases.csv`, `dbt/macros/cleaning.sql` (city_key) |
| P43 | scraped headline mixes title and company | 1,160 (382 title only) | parsed into both | `dbt/models/staging/stg_scraped_profiles.sql` |
| P44 | job-title abbreviations (PM, EM, AE ...) | 1,179 (vendor + CRM) | expanded (seed) | `dbt/seeds/title_aliases.csv` |
| P45 | duplicate contacts inside the CRM | 31 | merged by shared email | `dbt/models/intermediate/people/int_people__strong_clusters.sql` |
| P46 | different people share name and company | 93 (name + company keys holding 2+ different LinkedIn slugs) | name is never a primary match key; guarded fallback only | `dbt/models/intermediate/people/int_people__name_company_candidates.sql` (guarded; name is never a primary key) |
<!-- END GENERATED: problems -->

## People merge

One row per person in `marts.dim_people`; every vendor, CRM and scraped record mapped exactly once in
`marts.person_source_map (source, record_id, person_id)`.

**How records are matched.**
1. **Strong identifiers:** two records are the same person if they share an email (any of a vendor record's emails)
   or a LinkedIn profile, after normalising case, whitespace and every LinkedIn URL shape to one slug. Matches are
   transitive (A-B and B-C means one person), computed as connected components with a recursive SQL closure
   (`int_people__strong_clusters`).
2. **Guarded name + company fallback:** the CRM has no LinkedIn and scraped profiles have no email, so those two
   sources can only meet through a vendor record, or by name. Name + company alone is unsafe: the same name at the same
   company is sometimes two different people (two LinkedIn profiles, or `ahmed.koch@` and `ahmed.koch2@`). So two
   clusters are linked only if they are the *only* two with that name + company, they don't both have a LinkedIn
   profile, they don't both have a work email at that company, and their cities don't contradict
   (`int_people__name_company_candidates`). Every candidate pair is kept with the guard that decided it, and the rule
   can be switched off with one variable.
3. **Survivorship** (`dim_people`): name from the CRM, then vendor, then scraped. Title and company *together* from the
   most recently observed record (people change jobs). Primary email = a work email at the current company, else the
   personal email (an old employer's address bounces). Phone from the CRM, the only source with phones.
4. **person_id** = `p_` + a hash of the person's smallest source record key: stable across rebuilds, never row order
   or random.

<!-- BEGIN GENERATED: people -->
**4,966 source records -> 2,907 unique people.** Email and LinkedIn matching alone gives 3,142; the guarded name + company rule adds 235 links and blocks 219 risky candidates.

| source | records | unique people in it |
|---|---|---|
| crm | 1,259 | 1,223 |
| scraped | 1,542 | 1,542 |
| vendor | 2,165 | 2,118 |

Evidence that the name + company links are real matches (record pairs where both values are known):

| comparison group | record pairs | city agrees | title agrees |
|---|---|---|---|
| known same person (shared email / LinkedIn) | 2,177 | 100.0% | 78.5% |
| name + company, passes guards 1-3 | 291 | 95.2% | 79.5% |
| name + company, proven different people | 315 | 12.6% | 6.4% |
<!-- END GENERATED: people -->

Tests: every source record mapped exactly once; `person_id` unique; no person combines two LinkedIn profiles, two
names, two cities or two work emails at one domain. Statistics and 10 tricky examples (transitive bridges, job changes,
same-name different people, blocked matches): [`docs/PEOPLE_MERGE.md`](docs/PEOPLE_MERGE.md).

## The seven answers

Also as a standalone page: [`docs/ANSWERS.md`](docs/ANSWERS.md). Every number comes from `pipeline/analysis.py`, and
every qualitative claim is checked by an assert in `pipeline/answers.py`, so a rebuild fails rather than publish a
sentence the data no longer supports.

<!-- BEGIN GENERATED: answers -->
### 1. "Customers say enrichment is slow. Is it?"

**Mostly no, but at one predictable time yes, and the cause is worker capacity, not the providers.**
Outside weekday mornings (and leaving aside runs whose worker died, below) the median enrichment takes
**22 s** from submit to result and **98%** finish within 2 minutes. On **weekdays 07:00-11:00 UTC**, which is
**31%** of all runs, the median wait is **3.2 min** and
**66%** take longer than 2 minutes. Almost all of that is queueing for a worker: the
median queue is **170 s vs 6 s**, while processing takes the same
~13 s in both. The same hours at weekends queue for 6 s, and weekday
demand in the rush is only 25%
higher than in the four hours after it, so the queue is a capacity shortfall exactly when Europe, the Gulf
and India are all working. Separately, **365 runs (4.7%)** lost
their worker and waited a median **26 min**, and **119 runs never finished**.

![Median queue wait by hour of day, weekdays vs weekends](docs/charts/q1_queue_by_hour.png)

![Distribution of total wait by segment](docs/charts/q1_wait_distribution.png)

**What to do**
- Add workers (or autoscale on queue depth) for weekdays 06:45-11:00 UTC. Alert when p90 queue wait goes over 60 s.
- Detect dead workers faster: each re-queue currently costs a median 21 minutes.
- Sweep runs whose heartbeat has stopped: 119 runs never returned a result, and those on our keys
  still hold the credits reserved for them (see Q7).
- Processing time is creeping up: the median went 12.1 s (Sep) ->
  14.9 s (Nov). Runs that request phone take ~27 s
  (phone providers are slower) and have been possible since 15 Oct.

**Method.** `marts.fct_enrich_runs`, customer workspaces, 1 Sep - 30 Nov 2026. Wait = queue (created -> picked
up) + processing (picked up -> finished). Medians and p90, not means (long right tail). Re-queued and
never-finished runs are reported separately.

**Caveats.** 1,273 free repeats are excluded: they are answered from cache in ~1 s
and would make us look faster. 117 runs start up to 5 s before they
were created (clock skew between hosts); their queue time is clamped to 0. The data has no worker counts, so "capacity"
is inferred from wait time rising while processing time and demand barely change. Processing time comes from the
runs' own timestamps (median 13 s). Laying each run's provider calls end to end would give
22 s, but runs of 30+ rows finish in a median 33% of their
summed call time, so calls run in parallel and call timestamps can't measure duration. Either way, processing is small
next to the weekday-morning queue.

### 2. "Who is eating our provider quota, and are we going to run out?"

**One customer eats the quota, and only the phone provider goes over it.** **Northpoint Recruiting (ws_014)**
made **43.7%** of all calls that count against quota in November (31,157 calls; the next
largest customer made 7.0%). Its calls grew from 6,342
in September to 31,157 in November. Internal and test workspaces burn another
**8.2%**. The phone provider **provider_e** already **went over its
4,600-call quota on 27 Nov** and ended November at
106% (calls kept being served: everything past the quota is beyond what we bought). At November's pace it
will use **107% in December, passing the quota on 29 Dec**. Every other provider stays at or below **56%**
on either projection. The biggest provider_e user is Primeharbor Staffing (25% of phone calls).

![Share of quota-counting calls by workspace, November](docs/charts/q2_quota_eaters.png)

![November actual and December projected quota use by provider](docs/charts/q2_forecast.png)

| provider | monthly quota | Nov calls | Nov % of quota | Dec at Nov pace | Dec on trend | over quota on (pace) |
|---|---|---|---|---|---|---|
| provider_a | 35,000 | 16,283 | 46.5% | 48% | 56% | - |
| provider_b | 17,100 | 7,397 | 43.3% | 44% | 52% | - |
| provider_c | 58,700 | 21,964 | 37.4% | 37% | 28% | - |
| provider_d | 34,600 | 17,663 | 51.0% | 51% | 54% | - |
| provider_e | 4,600 | 4,891 | 106.3% | 107% | 74% | 29 Dec |
| provider_f | 7,000 | 3,113 | 44.5% | 45% | 30% | - |

**What to do**
- Buy more provider_e quota for December now, or cap phone lookups per workspace. (Phone also loses money: see Q3.)
- Put a per-workspace monthly call budget on Northpoint Recruiting (ws_014) and agree overage pricing with them.
- Move internal QA, demo and test workspaces to sandbox or separate keys. They are not customers and burn real quota.
- provider_c has been rate-limiting us (HTTP 429) since **10 Nov**: 7,097 calls. Each one
  falls through to provider_a, which is more expensive, and adds a call. Raise our rate limit with provider_c.

**Method.** A call counts when it uses our keys (`managed`) and returns HTTP 200, hit or miss (DATA.md). BYOK
calls, 429s and 503s don't count. 2,159 duplicate call lines are removed first. Forecasts: *pace* = the last 28
days' daily average x 31 (exactly 4 weeks, so weekends are weighted correctly); *trend* = least-squares line
through the last 8 weeks of daily calls (or since launch for phone). Marts: `agg_quota_daily`,
`agg_quota_by_workspace`, `agg_quota_forecast`.

**Caveats.** Phone launched on 15 Oct, so provider_e has 6.7 weeks of history. Its trend line is pulled down by
the launch spike, which is why the two methods disagree (107% vs 74%).
November's pace is the safer basis for buying quota. provider_c's counted calls dropped because 429s don't count;
if the rate limit is lifted, its usage returns to its earlier level, still far under quota.

### 3. "Are we losing money on any customers?"

**Not on any paying customer, but we lose money on one product: phone enrichment on the Scale and Growth plans.**
From September to November all 26 customers paying today, and all 16 who have since
cancelled, earned more than their provider costs: $35,311 revenue against $2,805 in provider fees.
The worst paying customer was still $12.83 ahead. The losses are elsewhere:

- **Phone enrichment is priced below cost.** A phone hit is charged 10 credits: $0.25 on Scale,
  $0.40 on Growth. But because 64% of provider_e lookups miss and fall through to the even
  pricier provider_f, a hit costs us **$0.41** in provider fees. Since launch on
  15 Oct, phone has lost **$393 on Scale** and **$21 on Growth**.
  Email, LinkedIn and company lookups are profitable on every plan.
- **Free and internal workspaces:** 26 of 28 free workspaces cost $90
  with no revenue (an acquisition cost). The 3 internal / test workspaces cost $363.

![Credit revenue minus provider cost by field and plan](docs/charts/q3_margin_by_plan_field.png)

![Revenue vs provider cost for the 10 paying customers with the highest cost](docs/charts/q3_top_cost.png)

**What to do**
- Reprice phone: at Scale's per-credit price, a phone hit must cost **17+ credits** to break even.
  Or charge per lookup instead of per hit, or stop the provider_f fall-through on Scale.
- Watch Northpoint Recruiting (ws_014): its provider cost went $56 ->
  $221 -> $364 a month on a fixed
  $666/month annual Scale plan. It is profitable today, but from September to
  November its cost grew 6.5x and its revenue only
  1.5x.

**Method.** `marts.fct_workspace_monthly` (revenue as earned: subscriptions prorated by day, annual plans / 12, plus
usage credits at the price of the plan being paid at run time) and per-call margins from `fct_provider_calls` joined
to `fct_enrich_runs`. Usage data covers Sep - Nov 2026.

**Caveats.** Provider fees are the only cost in the data (no hosting, support or salaries), so this is a contribution
margin. Invoices contain only subscription fees: I assume usage credits are billed and collected at the plan price.
Over-charged credits (2026-11-03 bug) are not counted as revenue; refunds are
subtracted.

### 4. "Are we growing? I need something for investors."

**Usage held up; revenue fell in November, and investors will see that, so explain it first.**
MRR grew every month from $2,010 (June) to **$13,879 in October**
($166,546 ARR, 39 paying customers). It then fell
**32% to $9,467** in November, when **16 customers cancelled between
6 and 17 Nov**. There had been zero cancellations since the first subscription
started on 4 June.
Usage did not fall: executed enrichment runs grew 46%
from September (1,970) to November (2,878), and held level from
October to November despite losing 16 customers, because the customers who stayed **nearly doubled**
their usage (1,331 runs in September -> 2,579 in November, 1.9x).

![MRR at month end, June to November](docs/charts/q4_mrr.png)

![Weekly executed runs by customer cohort](docs/charts/q4_weekly_runs.png)

| month | new signups | MRR | paying customers | runs executed | active workspaces |
|---|---|---|---|---|---|
| 2026-06 | 9 | $2,010 | 7 | - | - |
| 2026-07 | 10 | $4,753 | 14 | - | - |
| 2026-08 | 15 | $6,561 | 23 | - | - |
| 2026-09 | 15 | $9,418 | 33 | 1,970 | 45 |
| 2026-10 | 14 | $13,879 | 39 | 2,865 | 61 |
| 2026-11 | 7 | $9,467 | 26 | 2,878 | 60 |

**The investor story, honestly told:** strong product pull (usage up 46%
in two months, retained customers' usage up 1.9x), 39 paying customers at the October peak, and a
one-off churn event in November that must be explained before raising. The churned customers' usage was flat
(137-164 runs a week from
September to early November) and then stopped within a single week: an event, not slow disengagement.

**What to do before talking to investors**
- Call the 16 customers who left. Cancellations cluster right after the 3 Nov release (CRM list views
  redesigned; the over-charge bug hit on 3 Nov) and the start of provider_c rate limiting
  (10 Nov). The data shows
  the timing but not the reason.
- New signups slowed to 7 in November (from 15 in September).
  Check whether marketing spend or the funnel changed.

**Method.** `marts.agg_mrr_movements`, `marts.dim_workspaces`, `marts.fct_enrich_runs`. MRR is measured at each month
end (annual plans / 12, usage credits excluded). Internal workspaces excluded. "Paying at 30 Nov" / "Cancelled in Nov" =
the workspace's status at the end of the data.

**Caveats.** Six months of billing and three of usage: too short for seasonality or cohort retention curves. Usage
before September is not in the data.

### 5. "Our three people sources overlap. How many unique people do we actually have, and which source should we trust for what?"

**4,966 records are 2,907 unique people.** 1,337 of them are found in only one source
(vendor 660, scraped 370, CRM 307), so every source adds people the others
don't have. The vendor file also contains 47 duplicate records and
the CRM 36.

**Trust each source for what it is good at.** (Email and LinkedIn are the keys records are matched on, so sources
"agreeing" on them proves nothing; for those fields, trust rests on coverage. Title, company and city are not match keys,
so agreement and recency are real evidence there.)

| field | trust | why |
|---|---|---|
| LinkedIn | **scraped** | it is the profile itself (100% filled); 7% of vendor records have none |
| Work email | **vendor**, then CRM | vendor has one on every record (100%), CRM on 83%; prefer one at the person's current company (vendor's can be an old employer's) |
| Phone | **CRM** | the only source with phones (59% of contacts; vendor and scraped have none) |
| Title, company | **scraped**, else the most recent record | when sources disagree on company, scraped is the newer record 66% of the time and vendor only 3%; vendor is the stalest source (median record from 10 Aug) |
| City | any | after normalising (Munich/München, Bengaluru/Bangalore, ...), records matched by email or LinkedIn agree on city 100% of the time (2,177 pairs; city played no part in those matches) |

![Unique people by the sources they were found in](docs/charts/q5_overlap.png)

![Share of records carrying each field, by source](docs/charts/q5_fill.png)

**What to do**
- Use `marts.dim_people` (one row per person, survivorship rules applied) and `marts.person_source_map` (every record
  -> its person) instead of any single source.
- Don't use vendor titles and companies for outreach targeting: they lag job changes. Prefer scraped or CRM.
- Renewing the vendor contract: it is the only source for 660 people and the main email source,
  but its job data is the stalest.

**Method.** People are matched on shared email or LinkedIn slug (after normalising LinkedIn URL shapes, case and whitespace),
grouped transitively. Because the CRM has no LinkedIn and scraped has no email, a guarded name + company rule links
235 more pairs: it only fires when exactly two clusters share the name + company and nothing
contradicts (two LinkedIn profiles, two work emails at that company, different cities). Without it there would be
3,142 people. Full method, statistics and 10 tricky examples: `docs/PEOPLE_MERGE.md`.

**Caveats.** There is no ground truth, so "trust" rests on coverage, agreement between sources and recency. A small
number of the 235 name + company links may join two different people (the evidence for the
rule is in `docs/DECISIONS.md` D29); the rule can be switched off with one dbt variable.

### 6. "Which channels bring us customers who actually pay, and what does each one cost us?"

**LinkedIn ads bring the customers who pay. Meta ads bring sign-ups who don't.** Of 70 customer
signups, 41 have paid at least one invoice. By the channel that first brought them:

- **LinkedIn ads:** 17 signups, **all 17 paid**, 11 still paying ($5,439 MRR).
  **$1,370** of ad spend per paying customer, recovered from their subscription revenue in **2.8 months**.
- **Google ads:** 15 signups, 7 paid. **$2,670** per paying customer, 9.5-month payback.
- **Meta ads:** 13 signups, only **2 paid and none still pay**. **$4,330** per paying
  customer that never pays back.
- **Referral** (7 of 8 paid) and **organic search** (7 of 13) cost nothing in ads.

Total ad spend Jun - Nov 2026: **$50,643**, of which $15,847 was LinkedIn spend
billed in AED and converted at the fixed peg (3.6725).

![Signups and paying customers by first-touch channel](docs/charts/q6_channels.png)

![Ad spend per paying customer, first vs last touch](docs/charts/q6_cac.png)

| first-touch channel | signups | ever paid | paying now | MRR now | ad spend | CAC | payback (months) |
|---|---|---|---|---|---|---|---|
| linkedin ads | 17 | 17 | 11 | $5,439 | $23,290 | $1,370 | 2.8 |
| google ads | 15 | 7 | 5 | $1,412 | $18,693 | $2,670 | 9.5 |
| organic search | 13 | 7 | 4 | $638 | $0 | - | - |
| referral | 8 | 7 | 6 | $1,978 | $0 | - | - |
| meta ads | 13 | 2 | 0 | $0 | $8,660 | $4,330 | - |
| email | 2 | 1 | 0 | $0 | $0 | - | - |
| direct | 2 | 0 | 0 | $0 | $0 | - | - |

**What to do**
- Move Meta budget ($8,660 in six months for 2 short-lived customers) into LinkedIn ABM.
- Build a referral programme: 7 of 8 referred signups paid, at zero ad cost.
- Don't cut Google brand search on this evidence: it is how people who already know us come back (see below).

**Why first touch.** The question is which channel *brings* customers. In all 15 signups where
first and last touch differ, the last touch is a Google search: someone who already knew us searching our name.
Last touch would credit Google with LinkedIn's customers. Under last touch Google looks like the best channel
(CAC $935) and LinkedIn 2.3x as expensive ($2,117). Both
are shown so the effect of the choice is visible.

**Method.** `marts.agg_marketing_channels`. Channel = UTM campaign, else source, else referrer, else direct (source,
medium and campaign spellings normalised in staging). "Paying" = paid at least one invoice (cash received). CAC = all Jun - Nov
spend on the channel's campaigns / its paying customers. Payback = CAC / average current MRR of its paying customers (revenue, not margin; provider costs are small next to
subscription revenue, see Q3).

**Caveats.** Small numbers (70 signups), so these are directions, not precise estimates. CAC uses ad spend only (no
salaries or content costs). Spend and signups are matched over the whole period, not lagged.

### 7. "What's our MRR, how is it moving, and where are we leaking revenue?"

**MRR is $9,467 on 30 Nov 2026 ($113,602 ARR) from 26 paying customers,
down from $13,879 a month earlier.** Since June, new customers added $10,993 and 10 upgrades
added $3,300. There were no downgrades and no win-backs. Churn was zero until November, when 16
cancellations removed **$4,826** in one month. The leaks:

1. **Failed payments, customer still active: $1,292** across
   5 customers ($845 of current MRR is not being collected).
   3 of them have two failed invoices and still have full access.
2. **Failed payments never recovered: $848** on subscriptions that later ended.
3. **Access is not revoked on cancellation.** All 16 cancelled customers still show their paid plan
   in the app. 4 of them ran 51 more enrichments after cancelling ($26 of
   provider cost, 1,049 credits charged that will never be billed).
4. **Costs with no revenue:** internal / test workspaces $363, free-plan usage
   $90, a refunded invoice $199, support credit
   refunds $39.
5. **Trust issues that will cost revenue later:** 2,161 credits are stuck in reservations on 96 runs
   that never finished, and a billing bug on 2026-11-03 over-charged 32 runs (104
   credits still owed back).

![MRR movements by month](docs/charts/q7_mrr_movements.png)

![Revenue leaks by type in USD](docs/charts/q7_leaks.png)

Customers with failed payments who still have access today:

| customer | workspace | plan | MRR | unpaid | failed invoices |
|---|---|---|---|---|---|
| Cedarwind Partners | ws_031 | growth | $199 | $398 | 2 |
| Peakpoint Staffing | ws_050 | growth | $199 | $398 | 2 |
| Boldfield Staffing | ws_010 | growth | $199 | $199 | 1 |
| Openstone Hiring | ws_017 | growth | $199 | $199 | 1 |
| Lumenpath Partners | ws_013 | starter | $49 | $98 | 2 |

**What to do**
- Dunning: retry failed cards, email, then suspend after a grace period. Today a failed payment changes nothing.
- Revoke paid access (and the paid-plan label) when a subscription ends.
- Release reservations on stalled runs, refund the 2026-11-03 over-charges and tell those customers. It is cheap,
  and it matters right after a churn wave.
- The $4,826 November churn dwarfs every other leak: interview those customers first (Q4).

**Method.** MRR from `marts.fct_mrr_monthly` / `agg_mrr_movements`: the subscription active at the last instant of each
month, annual / 12. Failed invoices still count as MRR (the contract stands) and are reported as unpaid MRR. Leaks from
`marts.fct_revenue_leaks`.

**Caveats.** Usage-based leaks only cover Sep - Nov. Credit revenue is assumed billed at the plan price (invoices only
show subscriptions). Void invoices (3 duplicate re-issues) are excluded everywhere.
<!-- END GENERATED: answers -->

## How this would run in production at Hyreflow

- **Scheduling.** The same Prefect flow, deployed to a Prefect work pool on a daily schedule after the day's
  `provider_calls` file lands (or triggered by its arrival), with retries on the load and dbt tasks. The flow code
  does not change; only the deployment does.
- **Incremental loading.** Provider calls are the only large, append-only source. Instead of dropping and reloading,
  the loader would load only files not already in `raw._load_manifest` (it already records each file's SHA-256, so a
  re-delivered file with changed contents is detected rather than silently skipped). `stg_provider_calls` and the
  call / run facts would become dbt `incremental` models keyed on `call_id` / `run_id`, merging new rows and
  reprocessing a short look-back window for late-arriving calls. Small tables (billing, people, attribution) stay full
  refreshes.
- **Freshness and volume checks.** dbt source freshness on the newest call, run and invoice timestamps (warn after one
  day, error after two), plus volume checks: a daily file with far fewer calls than usual, or a new JSON schema (as
  happened on 2026-10-20), should stop the run instead of loading quietly.
- **Alerts.** Prefect automations post to Slack / PagerDuty when a flow run fails, and a failing dbt test fails the
  flow. Tests get severities: duplicate keys or broken joins *error* and block the marts; drift such as a new city
  spelling *warns* and opens a ticket. The operational findings here would become alerts too: queue p90 above a
  threshold, a provider above 80% of its monthly quota, a failed invoice on an active subscription, a run with no
  heartbeat for 15 minutes.
- **Stable person IDs.** Keep a `person_id` mapping table so an ID survives when a new record with a smaller key joins
  the person, instead of being re-derived.
- **Engineering hygiene.** CI runs `dbt build` against a small fixture of each source on every pull request; secrets
  come from the environment, not the repo; and on a warehouse (BigQuery / Snowflake) the same dbt project would run
  with adapter changes only.

## Tests and verification

<!-- BEGIN GENERATED: tests -->
`dbt build` on the last rebuild: **46 models, 7 seeds and 217 tests, all passing.**
<!-- END GENERATED: tests -->

Kinds of test: primary keys (`unique`, `not_null`); allowed values for every status / type column; `relationships`
between every fact and its dimension; and singular tests that prove each fix against the data. Examples: the free-repeat
rule matches the runs that made no calls; every credit reservation is settled unless its run stalled; duplicate call lines are identical copies; no
subscriptions overlap; the MRR bridge balances; quota calls, provider cost, credit revenue, ad spend and MRR reconcile
between marts and sources; every people record is mapped exactly once; no person is over-merged.

`make verify` rebuilds from an empty database, rebuilds again, and checks that every table's row count and checksum,
every chart, the generated docs and this README are identical, and that the committed docs equal what the data
produces. Result: [`docs/VERIFICATION.md`](docs/VERIFICATION.md).

## Limitations and next steps

- **Short history:** six months of billing and three of usage, with only tens of customers. Channel CAC, churn and
  the quota forecasts are directional, not statistically tight.
- **Costs:** provider fees are the only cost in the data, so "margin" is a contribution margin before hosting, support
  and salaries. Usage credits are assumed billed and collected at the plan price; invoices only show subscriptions.
- **Causes the data cannot show:** the November cancellation wave lines up in time with a release, a billing bug and
  provider rate limiting, but the reason needs customer interviews. The weekday-morning queue is attributed to worker
  capacity from the shape of the data; worker counts are not in the data.
- **People merge:** there is no ground truth. A few name + company links may join two people (see the evidence
  table); fuzzy name matching was not added because nothing in the data needs it.
- **Not fixed because no answer uses them:** request-filter aliases in `enrich_runs.request_json`; product events are
  used only as a cross-check.
- **Next:** incremental loading and the production items above; per-customer quota budgets; a cohort retention view
  once there is more history; repricing analysis for phone enrichment.

## Built with AI assistance

Built with Claude Code (Anthropic) as a pair-programmer, working in stages with my review and approval at each step:
profiling, skeleton, staging fixes, people merge, marts, answers, verification. Each stage is one commit. Every
non-obvious decision, the alternatives considered and the evidence for the choice are logged in
[`docs/DECISIONS.md`](docs/DECISIONS.md).

---

Repository layout: `raw/` source data (unchanged) · `pipeline/` loader, flow, analysis, charts, report generators ·
`dbt/` models, tests, seeds, macros · `profiling/` the Stage 1 profiler · `docs/` decisions, problems, profile, people
merge, answers, charts, verification · [`BRIEF.md`](BRIEF.md), [`DATA.md`](DATA.md) the assignment as delivered.
