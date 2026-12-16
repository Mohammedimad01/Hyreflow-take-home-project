# Decisions log

Each non-obvious decision, the alternatives considered, and why this one was chosen.
Problem numbers (P01…) refer to `docs/DATA_PROBLEMS.md`.

## Stage 1: profiling

### D01. Commit `raw/` to the repo unchanged
- **Chosen:** `raw/` lives in the repo exactly as delivered (verified byte-identical to the zip). Nothing writes to it.
- **Alternatives:** a download step; Git LFS.
- **Why:** the brief says one command rebuilds everything *from `raw/`*. Making the reviewer fetch data first adds a step that can fail. Total size is 76 MB with no file above 3 MB, well within GitHub limits, so LFS adds setup for no benefit.

### D02. Profile in Python/pandas; fix in SQL
- **Chosen:** `profiling/profile_raw.py` reads the raw files directly and *generates* `docs/PROFILE_REPORT.md` and `docs/DATA_PROBLEMS.md`. The fixes themselves will live in dbt staging models.
- **Alternatives:** profile in SQL after loading; write the problems table by hand.
- **Why:** profiling has to happen before the database design is decided. Generating the table from code means every count in it is reproducible, which satisfies the rule that every number must come from code. The SQL fixes will be checked against these counts with dbt tests, so the two implementations cross-check each other.

### D03. Zone-less timestamps are UTC
- **Chosen:** `2026-09-25 18:04:05` (20 plan-history rows, P05) is read as UTC.
- **Why:** DATA.md states "Timestamps are UTC unless they carry an offset". Consistent with this, the zone-less plan-history rows line up with workspace `created_at` to within the dropped milliseconds.

### D04. The free-repeat rule is anchored on `created_at` of the last executed run
- **Chosen:** walk each (workspace, fingerprint) in `created_at` order. A run within 15 minutes of the *anchor* is a free repeat. Otherwise it is executed and becomes the new anchor. Free repeats never move the anchor.
- **Alternatives:** anchor on `started_at` or `finished_at` of the previous run; compare with the immediately previous run, which lets free repeats restart the window.
- **Why:** DATA.md defines the rule ("within 15 minutes of the last time we actually ran it… free repeats don't restart the 15 minutes"). The `created_at` anchor reproduces the 1,288 runs that have zero provider calls and no ledger entries **exactly** (1,288/1,288, no false positives). Anchoring on started_at or finished_at gets ~140 wrong in each direction. No repeat lands exactly on 900 s, so `<` vs `<=` makes no difference.

### D05. Duplicate provider-call lines are deduplicated on `call_id`
- **Chosen:** keep one row per `call_id` (P15, 2,159 duplicate lines).
- **Alternatives:** treat them as real repeated calls.
- **Why:** every duplicate is byte-identical and on the adjacent line of the same file, and no `call_id` has conflicting content. The credit ledger independently confirms it: ledger `charge` equals the sum of call credits for 6,332 of 6,364 runs after dedup, but only 5,670 if duplicates are kept.

### D06. Empty `byok` is inferred from behaviour, not defaulted
- **Chosen:** the 5 workspaces with blank `byok` (P02) are `false`, because all their provider calls use `managed` keys and they have credit-ledger entries.
- **Alternatives:** default to false silently; treat as unknown and exclude.
- **Why:** the data answers the question, so there is no need to guess. A dbt test will assert that `byok` agrees with call `key_type` for every workspace, so this stays checked if data changes.

### D07. AED ad spend is converted at the fixed peg 3.6725
- **Chosen:** LinkedIn spend from Jun to Sep is in AED (P31). Convert at 3.6725 AED per USD.
- **Alternatives:** daily FX rates from an API.
- **Why:** the UAE dirham has been pegged to the USD at 3.6725 since 1997, so a constant rate is exact, not an approximation. It also keeps the build offline and deterministic. The data agrees: median LinkedIn CPC in AED ÷ median CPC in USD = 3.68.

### D08. A workspace's plan comes from billing, not `workspaces.plan`
- **Chosen (proposed):** a workspace is on a paid plan while it has an active subscription, otherwise free.
- **Why:** `workspaces.plan` and plan history are never updated on cancellation (P03). 16 customers who cancelled still show a paid plan. Billing is the system of record for what someone pays.

### D09. Internal workspaces are an explicit list, not a regex
- **Chosen (proposed):** a small dbt seed `internal_workspaces.csv` (ws_015 Sales Demo Workspace, ws_022 zz_test_do_not_use, ws_030 Internal QA), each with a reason.
- **Alternatives:** match names on `test|demo|internal` at build time.
- **Why:** a regex would silently include a real customer called "Demo Recruiting Ltd". An explicit list is reviewable. Evidence for all three: name, identical creation timestamp `2026-05-04 00:00:00.000`, `scale` plan with no subscription or invoice. They stay in quota usage, because their calls burn real quota (15,613 quota-counting calls).

### D10. Name + company is not a safe primary match key (decision on the fallback deferred to Stage 4)
- **Evidence:** 93 name+company keys contain records with two *different* LinkedIn slugs, i.e. provably different people (e.g. two Aisha Fischers at Cedarline). CRM has `ahmed.koch@` and `ahmed.koch2@` at the same company.
- **But:** CRM has no LinkedIn and scraped has no email, so they can only meet through a vendor record or by name. 111 CRM-only/scraped-only pairs have a *unique* name+company. Their city agrees 85.6% and title 87.4% of the time, the same as known true matches (86.9% / 83.9%) and far above same-name people at different companies (34% / 30%).
- **To decide in Stage 4:** whether to add a guarded fallback (unique name+company, no conflicting email or slug, city does not contradict).

## Stage 2: skeleton and load

### D11. Everything runs in Docker; the code is bind-mounted, `raw/` is mounted read-only
- **Chosen:** two Compose services. `db` is `postgres:16.11`. `pipeline` is `python:3.12.12-slim` with the pinned dependencies. The repo is mounted at `/app`, and `raw/` is mounted again on top of it **read-only**.
- **Why:** the reviewer needs only Docker. The read-only mount makes "never modify raw/" a property of the setup rather than a promise: any write would fail. Mounting the code instead of copying it into the image means a code change needs no image rebuild.
- Postgres is published on host port **5433**, not 5432, so it can't clash with a Postgres the reviewer already runs.

### D12. Pin every dependency, including transitive ones
- **Chosen:** `requirements.txt` lists exact top-level pins. `requirements.lock` holds the full resolved set (143 packages). The image installs the lock with `--no-deps` and then runs `pip check`.
- **Alternatives:** top-level pins only; Poetry/uv.
- **Why:** top-level pins alone still let a sub-dependency change between today and the review. A plain lock file needs no extra tool.
- **dbt-core 1.11.17, not 1.12.x:** every 1.12 release depends on `dbt-core-experimental-parser`, whose install step downloads a wheel from GitHub. That is an extra network dependency at build time, and it failed in my environment. 1.11.17 is the latest release without it. Nothing we need is 1.12-only.

### D13. The loader keeps the raw data verbatim and traceable
- **Chosen:** Python `csv` + Postgres `COPY`. Every column is `text`, and an empty field stays `''` (never turned into NULL), because "empty" vs "missing" is itself something staging has to decide. JSONL files are stored one line per row as text, and staging parses them. All 91 `provider_calls/*.jsonl` files go into one table. Every row carries `_source_file` and `_row_number`.
- **Safety checks:** the loader fails if a file in `raw/` has no loader entry, so a new file can't be silently ignored. It fails if a CSV row has the wrong number of fields. It re-counts rows in the database against rows read from disk. `raw._load_manifest` stores each file's SHA-256. The whole load is one transaction.
- **Alternatives:** `pandas.to_sql` (infers types, turns '' into NaN, and is slow); loading JSON as `jsonb` (normalises the text, so it is not verbatim).

### D14. A rebuild drops every schema the pipeline owns before building
- **Chosen:** the first Prefect task drops `raw, seeds, staging, intermediate, marts, audit`.
- **Alternatives:** rely on `dbt build --full-refresh`.
- **Why:** dbt replaces the models that exist, but a model deleted from the code would linger as a stale table. Dropping the schemas makes "rebuild" mean rebuild.

### D15. Models are materialised as tables
- **Why:** the data is small, so tables are cheap. They make the build fully materialised at the end of `make rebuild`, they can be fingerprinted, and charts query them fast. Views would re-run the people merge on every query.

### D16. Prefect runs with its temporary local API
- **Chosen:** `python -m pipeline.flow`. Prefect starts a temporary in-process API for the run (about 10 s) and stops it at the end. There is nothing to install or keep running.
- **Why:** step-level logging, timing and failure location, with no server. dbt runs as a subprocess with its output streamed into the Prefect log. Any failing step fails the flow with a non-zero exit code.

### D17. Idempotency is checked by fingerprinting every table
- **Chosen:** `make fingerprint` prints, for every table in the managed schemas, the row count and the MD5 of all rows rendered as text and **sorted**. Sorting makes the checksum independent of physical row order.
- **Result at Stage 2:** two consecutive rebuilds give identical fingerprints for all 18 tables.

## Stage 3: staging models, fixes and tests

### D18. Staging reads one source; fixes that need two sources live in intermediate
- **Chosen:** each `stg_*` model selects from exactly one raw table, plus the reviewed mapping seeds. Fixes that need a second source are intermediate models: byok inferred from call keys (`int_workspaces`), free repeats (`int_run_free_repeats`), ledger vs calls (`int_run_credits`).
- **Why:** this is the standard dbt layering. A staging model can be read and tested on its own, and the place a fix lives says what it depends on.

### D19. Mappings are seeds (CSV in the repo), not CASE statements buried in SQL
- **Chosen:** `city_aliases`, `title_aliases`, `utm_campaigns`, `utm_sources`, `referrer_channels`, `currency_rates`, `internal_workspaces`.
- **Why:** a reviewer can read and change a mapping without reading SQL. Tests make them complete: every non-placeholder city and title must map (`not_null` where the raw value is real), and every UTM campaign and source must exist in its seed (`relationships`). A new spelling in the data fails the build instead of silently becoming null.

### D20. Canonical names: expand abbreviations, but don't merge different titles
- Cities: `Bengaluru` (official name since 2014; Bangalore maps to it), `Munich` (English, like the other six).
- Titles: PM, EM, AE, Mktg Manager, Data Eng. and SWE are expanded. **Not** merged: Software Developer vs Software Engineer, Sales Lead vs Head of Sales, Talent Acquisition vs Recruiter. They may be the same job, but deciding that is a judgement the data doesn't support, and merging would throw away information.

### D21. A run is "stalled" if it never finished and its worker went silent well before the data ends
- **Rule:** `finished_at` is null and `heartbeat_at` is more than 60 minutes before `data_end_utc` (2026-12-01). Both are fixed project vars. Using `now()` would make the output change depending on when the build runs.
- **Why 60 minutes:** comfortably longer than the ~20 minutes a dead worker takes to be re-queued (P09). It doesn't affect this data: the *least* silent of the 124 had been silent 16.6 hours. A test enforces `status in (stalled, running)` ⇔ `finished_at is null`.

### D22. Clock skew: clamp queue time at 0; total = queue + processing
- 117 runs start up to 4.9 s before they were created (P08). A negative wait is impossible, so `queue_seconds = greatest(started − created, 0)`. `total_seconds` is defined as queue + processing so the three always add up. Raw timestamps are kept, and `has_clock_skew` flags the rows.

### D23. Credits: bill from the calls, net of refunds, and track what is still owed back
- `credits_due = min(ledger charge, credits earned by the calls)`. The 32 over-charged runs on 2026-11-03 pay only for what their calls earned.
- `credits_net = min(charge − refund, call credits)` is the revenue we recognise. `credits_owed_back = max(charge − refund − call credits, 0)`.
- **Found by a test:** my first version (`due − refund`) went negative for run_005653. It was over-charged by 1 and later refunded in full, so the refund had already returned the over-charge. 105 credits were over-charged in total, and 104 are still owed back.

### D24. Attribution channel = campaign, else source, else referrer, else direct
- The campaign is the most specific tag and maps 1:1 to the ad platforms in `ad_spend`. A test proves it never contradicts the source where both exist. Medium is ignored because it is unreliable (LinkedIn traffic tagged `cpc`).
- A signup with no last-touch UTM never has a first-touch UTM either, so last touch falls back to the same referrer rule. Whether to report first- or last-touch is a Stage 5 decision.

### D25. Phones become E.164; a test proves no real number is dropped
- Every phone in the data is a US number: 11 digits starting with 1 → `+1…`; 10 digits → `+1` prepended. Placeholders become null. A test fails if any non-placeholder raw phone ends up null.

### D26. Time zones never depend on the session
- `to_utc()` converts values with Z or an offset using that offset, and treats zone-less values explicitly as UTC (`::timestamp at time zone 'UTC'`), so the parse doesn't depend on the server's `TimeZone`. `PGTZ=UTC` is set for the pipeline so values also *display* as UTC, which keeps the fingerprints stable.

### D27. Two independent implementations of every problem count must agree
- The profiler counts every problem in pandas from the raw files. `audit.audit_data_problems` counts them again in SQL from the loaded data and records the file each fix lives in. `make check-problems` compares the two: 46/46 agree. The README problems table will be generated from the audit model.

### D28. Generic tests written in the repo instead of the dbt_utils package
- `unique_combination_of_columns` and `expression_is_true` are 5 lines each in `dbt/tests/generic/`. A dbt package would mean `dbt deps` downloading from the internet on every fresh build: another thing that can fail on the reviewer's machine, for two trivial macros.

## Stage 4: people merge

### D29. Match on email and LinkedIn slug; link by name + company only under four guards
- **Strong rule:** two records are the same person if they share an email (any of a vendor record's emails) or a LinkedIn slug. Groups are formed transitively (connected components). This alone gives 3,142 people from 4,966 records. Tests show it never puts two names, two slugs, two cities or two work emails at one domain into one person.
- **Why a fallback is needed:** the CRM has no LinkedIn and scraped profiles have no email. Without a name rule, a CRM contact and a scraped profile of the same person can never meet unless a vendor record bridges them.
- **Why name + company alone is unsafe:** 93 name+company keys hold two different LinkedIn slugs (e.g. two Aisha Fischers at Cedarline), and the CRM holds ahmed.koch@ *and* ahmed.koch2@ at Quillsoft.
- **Chosen guards:** link two strong clusters only if (1) they are the *only* two clusters with that name + company, (2) they don't both have a LinkedIn slug, (3) they don't both have a work email at that company, and (4) their cities don't contradict.
- **Evidence:** pairs passing guards 1–3 agree on city 95.9% and title 80.0% of the time, like known true matches (100% / 78.5%) and unlike pairs proven to be different people (15.6% / 8.6%). That implies roughly 95% of them are true matches. Guard 4 removes most of the rest, because true matches agree on city 100% of the time.
- **Outcome:** 454 candidate pairs. 235 linked; 126 blocked as ambiguous (3+ people with the name), 66 by two LinkedIn profiles, 21 by two work emails, 6 by city. Final: **2,907 people**. All 112 CRM + scraped people exist only because of this rule.
- **Alternatives:** no fallback (3,142 people; overstates unique people by 235 and never links CRM to scraped); plain name + company (merges the provably different pairs above); fuzzy name matching (no evidence it's needed, since names match exactly after case and accent folding, and it adds risk).
- **Kept reversible:** `--vars '{people_name_company_fallback: false}'` switches it off (tested: 3,142 people, all tests pass). Every candidate pair and the guard that decided it is kept in `int_people__name_company_candidates`, so a reviewer can audit each one.

### D30. Connected components in recursive SQL; person_id = hash of the smallest member
- **Chosen:** a recursive CTE computes the transitive closure (follow edges until no new pairs appear; `UNION` de-duplicates, so it terminates). A record's cluster is the smallest record key it can reach. The same pattern runs twice: on records (strong identifiers), then on strong clusters (fallback links).
- **Alternatives:** union-find in Python; iterative label propagation in dbt.
- **Why:** it stays inside dbt, so it is tested like every other model and runs in the same `dbt build`. Clusters are tiny (max 4 records), so the closure is cheap.
- **person_id** = `'p_' + first 16 hex of md5(smallest record_key in the person)`. It is derived from source records, not row order or randomness, so it is identical on every rebuild. Trade-off: if a new record with a smaller key joins that person, the id changes. A production version would keep an id-mapping table to carry ids forward (noted for the README).

### D31. Survivorship: which source wins for each field
- **Name:** CRM > vendor > scraped. All records of a person share the same folded name, so this only picks the display form. CRM is human-typed and splits first/last.
- **Title + company:** taken *together* from the most recently observed record that has a company. People change jobs: for 65 LinkedIn slugs vendor and scraped disagree on company, and each record's work email matches its own company (3,205 of 3,205), so these are job moves, not errors. The newer record is the current job. Ties: scraped > vendor > crm.
- **Primary email:** (1) work email at the current company, (2) else personal email, (3) else a former employer's work email. Found via the examples: my first rule picked "most recent work email", which for a job-changer is the old employer's address, and that will bounce.
- **City:** most recent non-null (all records of a person agree anyway). **Phone:** CRM only (no other source has phones). **LinkedIn:** the person's single slug.

### D32. Analyze each table as dbt creates it
- A table that was just created has no planner statistics until autovacuum runs. The people report's queries hit that window and took 2+ minutes instead of 1 s. A dbt `post-hook: analyze {{ this }}` on every model fixes it. Full rebuild: 36 s.

### D33. The people report is generated, with examples picked by rule
- `docs/PEOPLE_MERGE.md` is written by `pipeline/people_report.py` as a Prefect step after `dbt build`. Each of the 10 examples is chosen by a query with an explicit `ORDER BY` (e.g. "first person whose records show two employers more than 60 days apart"), never a hand-picked id. So it regenerates identically and stays true if the data changes. Reviewing the examples caught two problems: the bounce-prone email rule (D31), and one example whose text claimed the wrong match type.
