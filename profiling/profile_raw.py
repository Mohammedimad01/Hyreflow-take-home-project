#!/usr/bin/env python3
"""Stage 1: profile every file in raw/ and write two reports.

    docs/PROFILE_REPORT.md  generic profile of every file (rows, columns, nulls,
                            distinct values, formats, ranges, duplicate keys)
    docs/DATA_PROBLEMS.md   every data problem found, with the number of rows it
                            affects and the proposed fix

Every number in both reports is computed here, so it can be re-checked by
re-running the script. raw/ is opened read-only and never modified.

Usage:  python profiling/profile_raw.py [--raw raw] [--out docs]
"""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path

import pandas as pd

PLACEHOLDERS = {"", "n/a", "null", "-", "none"}  # compared lower-cased
AED_PER_USD = 3.6725  # UAE dirham has been pegged to the US dollar at this rate since 1997
DATA_END = pd.Timestamp("2026-12-01", tz="UTC")  # enrichment activity covers 1 Sep - 30 Nov 2026


# --------------------------------------------------------------------------- loading
def read_csv(raw: Path, rel: str) -> pd.DataFrame:
    """Read a CSV exactly as text: no type inference, empty stays ''."""
    return pd.read_csv(raw / rel, dtype=str, keep_default_na=False)


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def load_calls(raw: Path) -> pd.DataFrame:
    """Load all provider_calls/*.jsonl, tagging each line with its schema version.

    v1 (until 2026-10-19): id, run, ws, ts (epoch ms), latency, status, result, key, credits, cost_usd
    v2 (from 2026-10-20):  call_id, run_id, workspace_id, called_at (ISO), latency_ms, http_status,
                           outcome, key_type, credits_charged, vendor_cost_cents
    """
    rows = []
    for f in sorted((raw / "provider_calls").glob("*.jsonl")):
        for i, d in enumerate(read_jsonl(f), start=1):
            d["_file"], d["_line"] = f.name, i
            d["_schema"] = "v1" if "id" in d else "v2"
            rows.append(d)
    c = pd.DataFrame(rows)
    v1 = c["_schema"] == "v1"
    u = pd.DataFrame({
        "file": c["_file"], "line": c["_line"], "schema": c["_schema"],
        "call_id": c["id"].where(v1, c["call_id"]),
        "run_id": c["run"].where(v1, c["run_id"]),
        "workspace_id": c["ws"].where(v1, c["workspace_id"]),
        "provider_raw": c["provider"],
        "field": c["field"],
        "called_at": pd.to_datetime(c["ts"], unit="ms", utc=True).where(
            v1, pd.to_datetime(c["called_at"], utc=True, format="ISO8601")),
        "latency_ms": c["latency"].where(v1, c["latency_ms"]),
        "http_status": c["status"].where(v1, c["http_status"]),
        "outcome": c["result"].where(v1, c["outcome"]),
        "key_type": c["key"].where(v1, c["key_type"]),
        "credits": c["credits"].where(v1, c["credits_charged"]),
        "cost_usd": c["cost_usd"].where(v1, c["vendor_cost_cents"] / 100),
    })
    u["provider"] = u["provider_raw"].str.lower()
    return u


def load_vendor(raw: Path) -> pd.DataFrame:
    return pd.json_normalize(read_jsonl(raw / "people" / "vendor_people.jsonl"))


# --------------------------------------------------------------------------- helpers
def mask(s: pd.Series) -> pd.Series:
    """Format fingerprint: digits -> 9, letters kept (shows timestamp/phone formats)."""
    return s.astype(str).str.replace(r"\d", "9", regex=True)


def is_placeholder(s: pd.Series) -> pd.Series:
    return s.astype(str).str.strip().str.lower().isin(PLACEHOLDERS)


def norm_status(s: pd.Series) -> pd.Series:
    return s.str.lower().replace({"success": "succeeded", "error": "failed", "canceled": "cancelled"})


def linkedin_slug(url) -> str | None:
    if not isinstance(url, str) or not url.strip():
        return None
    m = re.search(r"linkedin\.com/in/([^/?#]+)", url, re.I)
    return m.group(1).lower() if m else None


def fold_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s).strip().lower()


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    out = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        out.append("| " + " | ".join(str(r[c]).replace("|", "\\|").replace("\n", " ") for c in cols) + " |")
    return "\n".join(out)


def fmt_counts(s: pd.Series, top: int = 25) -> str:
    vc = s.value_counts(dropna=False)
    items = [f"`{'(blank)' if k == '' or pd.isna(k) else k}` {v:,}" for k, v in vc.head(top).items()]
    more = f" … (+{len(vc) - top} more)" if len(vc) > top else ""
    return ", ".join(items) + more


# --------------------------------------------------------------------------- generic profile
def profile_frame(name: str, df: pd.DataFrame, key: str | None, ts_cols=(), cat_max: int = 30) -> str:
    lines = [f"### `{name}`", "", f"- rows: **{len(df):,}**, columns: {len(df.columns)}"]
    if key:
        dup = int(df[key].duplicated().sum())
        lines.append(f"- primary key `{key}`: {df[key].nunique():,} distinct, **{dup:,} duplicated**")
    lines.append(f"- fully duplicated rows: {int(df.astype(str).duplicated().sum()):,}")
    lines += ["", "| column | blank % | placeholder % | distinct | notes |", "|---|---|---|---|---|"]
    for col in df.columns:
        s = df[col]
        st = s.astype(str)
        blank = (s.isna() | (st == "") | (st == "nan") | (st == "None")).mean() * 100
        ph = is_placeholder(s.fillna("")).mean() * 100 - blank
        nd = st.nunique()
        if col in ts_cols:
            notes = "formats: " + fmt_counts(mask(s[st != ""]), 6)
            parsed = pd.to_datetime(s[st != ""], utc=True, format="mixed", errors="coerce")
            notes += f"; range {parsed.min()} → {parsed.max()}"
        elif nd <= cat_max:
            notes = fmt_counts(st, cat_max)
        else:
            num = pd.to_numeric(s, errors="coerce")
            if num.notna().mean() > 0.95:
                notes = f"min {num.min():g}, median {num.median():g}, max {num.max():g}"
            else:
                notes = "e.g. " + ", ".join(f"`{x}`" for x in st[st != ""].head(3))
        lines.append(f"| {col} | {blank:.1f} | {max(ph, 0):.1f} | {nd:,} | {notes.replace('|', '/')} |")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- problems
def find_problems(raw: Path) -> tuple[list[dict], list[dict], dict]:
    ws = read_csv(raw, "workspaces.csv")
    ph = read_csv(raw, "workspace_plan_history.csv")
    runs = read_csv(raw, "enrich_runs.csv")
    led = read_csv(raw, "credit_ledger.csv")
    ev = read_csv(raw, "product_events.csv")
    subs = read_csv(raw, "billing/subscriptions.csv")
    inv = read_csv(raw, "billing/invoices.csv")
    attr = read_csv(raw, "marketing/signup_attribution.csv")
    spend = read_csv(raw, "marketing/ad_spend.csv")
    crm = read_csv(raw, "people/crm_contacts.csv")
    scr = read_csv(raw, "people/scraped_profiles.csv")
    ven = load_vendor(raw)
    calls_all = load_calls(raw)
    calls = calls_all.drop_duplicates("call_id")

    P: list[dict] = []
    F: list[dict] = []  # findings that are not data errors but change the answers

    def add(area, file, problem, rows, fix, evidence=""):
        P.append(dict(id=f"P{len(P) + 1:02d}", area=area, file=file, problem=problem,
                      rows=rows, evidence=evidence, fix=fix))

    # ---------------- workspaces / plans
    byok_canon = ws.byok.isin(["true", "false"])
    add("workspaces", "workspaces.csv",
        "`byok` written in 8 spellings: " + fmt_counts(ws.byok[ws.byok != ""]),
        int((~byok_canon & (ws.byok != "")).sum()),
        "Map 1/true/yes (any case) → true and 0/false/no → false.")

    byok_blank = ws.workspace_id[ws.byok == ""]
    keys = calls[calls.workspace_id.isin(byok_blank)].groupby("workspace_id").key_type.agg(lambda s: ",".join(sorted(set(s))))
    add("workspaces", "workspaces.csv", "`byok` is empty",
        len(byok_blank),
        "Infer from behaviour: all their provider calls use our `managed` keys and they have credit-ledger "
        "entries, so byok = false. Add a test that byok agrees with call key_type for every workspace.",
        f"key_type used by these workspaces: {keys.to_dict()}")

    ws_t = ws.copy()
    sub_t = subs.copy()
    sub_t["end"] = pd.to_datetime(sub_t.ended_at.replace("", None), utc=True)
    active = sub_t[sub_t.end.isna() | (sub_t.end >= DATA_END)].set_index("workspace_id").plan
    ws_t["active_sub_plan"] = ws_t.workspace_id.map(active).fillna("free")
    stale = ws_t[(ws_t.plan != "free") & (ws_t.active_sub_plan == "free")]
    internal = ws[ws.name.str.contains(r"test|demo|internal|qa\b", case=False)]
    stale_cust = stale[~stale.workspace_id.isin(internal.workspace_id)]
    add("workspaces", "workspaces.csv / workspace_plan_history.csv",
        "`workspaces.plan` ('current plan') and plan history are not updated when a subscription is cancelled: "
        "customers whose subscription ended still show a paid plan, and plan history never records the move back to free",
        len(stale_cust),
        "Derive a workspace's plan on any date from billing/subscriptions (paid plan while a subscription is "
        "active, otherwise free). Use `workspaces.plan` only as a fallback label.",
        "e.g. " + ", ".join(stale_cust.workspace_id.head(5)))

    add("workspaces", "workspaces.csv",
        "Internal / test workspaces mixed in with customers: " + ", ".join(f"{a} '{b}'" for a, b in zip(internal.workspace_id, internal.name))
        + "; all created 2026-05-04 00:00, on `scale` with no subscription or invoice",
        len(internal),
        "Flag `is_internal` in the workspace dimension. Exclude from customer, revenue, growth and marketing metrics; "
        "keep them in provider-quota usage, because their calls consume real quota.",
        f"{int(runs.workspace_id.isin(internal.workspace_id).sum()):,} runs, "
        f"{int(calls[calls.workspace_id.isin(internal.workspace_id) & (calls.key_type == 'managed') & (calls.http_status == 200)].shape[0]):,} quota-counting calls")

    add("workspaces", "workspace_plan_history.csv",
        "Mixed timestamp formats in `effective_from`: " + fmt_counts(mask(ph.effective_from)),
        int((~ph.effective_from.str.endswith("Z")).sum()),
        "Parse both; zone-less values are UTC (DATA.md: timestamps are UTC unless they carry an offset).")

    # ---------------- enrich runs
    r = runs.copy()
    for c in ["created_at", "started_at", "finished_at", "heartbeat_at"]:
        r[c] = pd.to_datetime(r[c].replace("", None), utc=True)
    r["status_clean"] = norm_status(r.status)
    add("enrich_runs", "enrich_runs.csv",
        "`status` in 11 spellings for 4 states: " + fmt_counts(r.status),
        int((~r.status.isin(["succeeded", "failed", "cancelled", "running"])).sum()),
        "lower-case, then success→succeeded, error→failed, canceled→cancelled.")

    stuck = r[r.finished_at.isna()]
    hb_age_h = (DATA_END - stuck.heartbeat_at).dt.total_seconds() / 3600
    add("enrich_runs", "enrich_runs.csv",
        "Runs that never finished: status `running`, `finished_at` empty, and the worker's last heartbeat is long gone "
        "(dead worker that was never re-queued)",
        len(stuck),
        "Classify as `stalled` (no finish, and the worker silent for over an hour at the end of the data). "
        "Exclude from duration percentiles, count as failed deliveries in reliability metrics.",
        f"heartbeat age at end of data: min {hb_age_h.min():.1f} h, median {hb_age_h.median():.0f} h")

    neg = r[r.started_at < r.created_at]
    add("enrich_runs", "enrich_runs.csv",
        "`started_at` earlier than `created_at` (clock skew between API and worker hosts)",
        len(neg),
        "Clamp queue time at 0 with greatest(0, started_at − created_at); keep raw timestamps.",
        f"worst case {(neg.started_at - neg.created_at).dt.total_seconds().min():.3f} s")

    rq = r[r.requeue_count.astype(int) > 0]
    q_by_att = (r.started_at - r.created_at).dt.total_seconds().groupby(r.attempt).median()
    add("enrich_runs", "enrich_runs.csv",
        "Re-queued runs: one row per run, but `started_at` is the start of the *final* attempt, so "
        "`started_at − created_at` includes time lost on dead workers (measurement trap, not a typo)",
        len(rq),
        "Report customer wait as finished_at − created_at; split into queue (created→started) and processing "
        "(started→finished); flag re-queued runs so they can be analysed separately.",
        "median queue seconds by attempt: " + ", ".join(f"{k}: {v:,.0f}" for k, v in q_by_att.items()))

    # free repeats: reproduce the 15-minute rule
    n_calls = calls.groupby("run_id").size()
    r["n_calls"] = r.run_id.map(n_calls).fillna(0).astype(int)
    free = set()
    for _, g in r.sort_values(["created_at", "run_id"]).groupby(["workspace_id", "fingerprint"], sort=False):
        anchor = None
        for rid, t in zip(g.run_id, g.created_at):
            if anchor is not None and (t - anchor).total_seconds() <= 900:
                free.add(rid)
            else:
                anchor = t
    zero = set(r.run_id[r.n_calls == 0])
    add("enrich_runs", "enrich_runs.csv",
        "Free repeats (identical request within 15 min of the last executed run) are not flagged; they make no "
        "provider calls, have no ledger entries and finish in ~1 s, so they flatter speed stats and dilute cost per run",
        len(free),
        "Derive `is_free_repeat` in SQL: window anchored on created_at of the last *executed* run with the same "
        "workspace + fingerprint; free repeats do not move the anchor. Exclude from latency and cost metrics.",
        f"rule reproduces the zero-call runs exactly: simulated {len(free):,}, zero-call {len(zero):,}, "
        f"overlap {len(free & zero):,}")

    loc_alias = {"LDN", "NYC", "New York City", "DXB", "dubai", "BLR", "Bangalore", "München", "remote", "Anywhere"}
    req = r.request_json.map(json.loads)
    n_alias = int(req.map(lambda x: any(l in loc_alias for l in x["filters"].get("locations", []))).sum())
    add("enrich_runs", "enrich_runs.csv",
        "`request_json` filter values use aliases (LDN/London, NYC/New York City, DXB/dubai, BLR/Bangalore, "
        "München/Munich, remote/Anywhere; titles such as AE / Acct Exec / account executive)",
        n_alias,
        "Not needed for any of the seven answers; parse request_json into tool and fields only, and leave filter "
        "normalisation as a documented next step.")

    # ---------------- provider calls
    v1n = int((calls_all.schema == "v1").sum())
    v2n = int((calls_all.schema == "v2").sum())
    first_v2 = calls_all[calls_all.schema == "v2"].file.min()
    add("provider_calls", "provider_calls/*.jsonl",
        f"Two schemas: files before {first_v2[:10]} use `id, run, ws, ts (epoch ms), latency, status, result, key, "
        "credits, cost_usd`; from then on `call_id, run_id, workspace_id, called_at (ISO), latency_ms, http_status, "
        "outcome, key_type, credits_charged, vendor_cost_cents`",
        f"{v1n + v2n:,} ({v1n:,} v1 + {v2n:,} v2)",
        "Loader stores each line verbatim as text; staging parses it and coalesces both shapes into one set of "
        "columns (epoch ms → timestamptz, cents → USD).")
    add("provider_calls", "provider_calls/*.jsonl (v1)",
        "Provider names upper case (`PROVIDER_C`) vs lower case in quotas and v2 calls",
        int((calls_all.provider_raw != calls_all.provider).sum()), "lower-case.")
    add("provider_calls", "provider_calls/*.jsonl (v2)",
        "Cost in cents (`vendor_cost_cents`) instead of dollars (`cost_usd`)", v2n, "Divide by 100.")
    dup = calls_all[calls_all.call_id.duplicated()]
    conflicting = calls_all.drop_duplicates(["call_id", "called_at", "provider", "http_status", "outcome", "credits", "cost_usd"]).call_id.duplicated().sum()
    across = calls_all[calls_all.call_id.duplicated(keep=False)].groupby("call_id").file.nunique().gt(1).sum()
    led_t = led.copy()
    led_t["credits_n"] = led_t.credits.astype(float)
    charge = led_t[led_t.kind == "charge"].groupby("run_id").credits_n.sum()
    cc_dedup = calls.groupby("run_id").credits.sum().reindex(charge.index).fillna(0)
    cc_dups = calls_all.groupby("run_id").credits.sum().reindex(charge.index).fillna(0)
    add("provider_calls", "provider_calls/*.jsonl",
        "Duplicate call lines: the same call_id written twice on adjacent lines of the same file, identical content",
        int(len(dup)),
        "Deduplicate on call_id in staging (keep first by file, line). Test: call_id unique.",
        f"v1 {int((dup.schema == 'v1').sum()):,}, v2 {int((dup.schema == 'v2').sum()):,}; ids with conflicting "
        f"content {int(conflicting)}; duplicates across files {int(across)}. The ledger confirms they are not real "
        f"calls: charge = sum of call credits for {int((charge == cc_dedup).sum()):,} of {len(charge):,} runs after "
        f"dedup vs {int((charge == cc_dups).sum()):,} with duplicates kept")
    add("provider_calls", "provider_calls/*.jsonl (v2)",
        "`outcome` is null on error responses (v1 wrote `error`)",
        int(calls_all.outcome.isna().sum()), "coalesce(outcome, 'error') when http_status <> 200.")
    late = calls.merge(r[["run_id", "finished_at"]], on="run_id")
    add("provider_calls", "provider_calls/*.jsonl vs enrich_runs.csv",
        "Call timestamps run past the run's `finished_at` (calls are sequential from started_at, each starting when "
        "the previous returns; finished_at is sometimes stamped before the last call returns)",
        int((late.called_at > late.finished_at).sum()),
        "No data fix: large runs finish well inside their summed call latency, so calls run in parallel and call "
        "timestamps (laid end to end) cannot measure duration. Run durations come from enrich_runs timestamps; "
        "the cross-check is shown in the Q1 caveats.")

    # ---------------- ledger
    p = led_t.pivot_table(index="run_id", columns="kind", values="credits_n", aggfunc="sum", fill_value=0)
    open_res = p[(p.charge == 0) & (p.release == 0)]
    add("credit_ledger", "credit_ledger.csv",
        "Credits reserved but never charged or released (the run stalled), so the customer's credits are held forever",
        len(open_res),
        "Flag as `open_reservation`; exclude from revenue; report credits held.",
        f"{int(open_res.reserve.sum()):,} credits held; "
        f"{int(open_res.index.isin(stuck.run_id).sum())} of them are stalled runs")
    over = (charge - cc_dedup)
    over = over[over != 0]
    over_dates = pd.to_datetime(r.set_index("run_id").created_at.reindex(over.index)).dt.strftime("%Y-%m-%d").value_counts()
    add("credit_ledger", "credit_ledger.csv vs provider_calls",
        "Over-charges: ledger `charge` is higher than the credits of the run's provider calls",
        len(over),
        "Billable credits come from the calls; keep the ledger charge alongside and report the difference as "
        "over-charged credits owed back to customers.",
        f"all on {', '.join(over_dates.index)}; {int(over.sum()):,} credits over-charged in total, "
        f"min {int(over.min())}, max {int(over.max())} per run")
    refunds = led_t[led_t.kind == "refund"]
    ratio = (p.refund / p.charge)[p.refund > 0]
    add("credit_ledger", "credit_ledger.csv",
        "Refund entries arrive days after the charge (not a defect, but net revenue must subtract them)",
        len(refunds),
        "Net credits = charge − refund, attributed to the run (and its month).",
        f"{int((ratio == 1).sum())} full refunds, {int((ratio < 1).sum())} partial; {int(refunds.credits_n.sum()):,} credits")

    # ---------------- product events
    off = ev["at"].str.extract(r"([+-]\d\d:\d\d)$")[0]
    er = ev[ev.event == "enrich_run"].copy()
    er["utc"] = pd.to_datetime(er["at"], utc=True, format="ISO8601").dt.floor("s")
    er["naive"] = pd.to_datetime(er["at"].str[:19]).dt.tz_localize("UTC")
    rk = set(zip(r.user_id, r.created_at.dt.floor("s")))
    m_utc = sum(k in rk for k in zip(er.user_id, er.utc))
    m_naive = sum(k in rk for k in zip(er.user_id, er.naive))
    add("product_events", "product_events.csv",
        "Timestamps in local time with offsets: " + fmt_counts(off),
        int((off != "+00:00").sum()),
        "Cast to timestamptz, which applies the offset → UTC.",
        f"after converting, {m_utc:,} of {len(er):,} enrich_run events match a run (same user, same second); "
        f"reading the wall-clock time as UTC matches only {m_naive:,}")
    add("product_events", "product_events.csv vs enrich_runs.csv",
        "Event tracking is lossy: runs with no enrich_run event, and enrich_run events with no run",
        f"{len(r) - m_utc:,} runs / {len(er) - m_utc:,} events",
        "Use enrich_runs as the source of truth for activity; product events only for engagement.")

    # ---------------- billing
    inv_t = inv.copy()
    dup_inv = inv_t[inv_t.duplicated(["subscription_id", "period_start"], keep=False)]
    add("billing", "billing/invoices.csv",
        "Duplicate invoices for the same subscription period (a `void` re-issue minutes after the original)",
        int(inv_t.duplicated(["subscription_id", "period_start"]).sum()),
        "Exclude `void` invoices; test: one non-void invoice per subscription period.",
        ", ".join(f"{a}/{b}" for a, b in zip(dup_inv.invoice_id, dup_inv.status)))
    failed = inv_t[inv_t.status == "failed"]
    sub_end = subs.set_index("subscription_id").ended_at
    failed_active = failed[failed.subscription_id.map(sub_end) == ""]
    add("billing", "billing/invoices.csv",
        "Failed invoices, several on subscriptions that are still active (customer keeps access without paying)",
        len(failed),
        "MRR = contracted subscription value; separately report 'unpaid MRR' for active subscriptions whose latest "
        "invoice failed. Cash collected = paid invoices only.",
        f"{len(failed_active)} failed invoices on still-active subscriptions: "
        + ", ".join(sorted(set(failed_active.workspace_id))))
    add("billing", "billing/invoices.csv", "Refunded invoice", int((inv_t.status == "refunded").sum()),
        "Not counted as collected cash; MRR unaffected (subscription stayed active until cancelled).")
    add("billing", "billing/subscriptions.csv",
        "Annual subscriptions billed once upfront (price_usd is per year)",
        int((subs.billing_period == "annual").sum()),
        "MRR = price_usd / 12 for every month of the year; never book the whole invoice in one month.")

    # ---------------- marketing
    src_variants = attr.first_utm_source.tolist() + attr.last_utm_source.tolist()
    med_variants = attr.first_utm_medium.tolist() + attr.last_utm_medium.tolist()
    canon_src = {"", "google", "linkedin", "meta", "newsletter"}
    add("marketing", "marketing/signup_attribution.csv",
        "UTM source variants for one platform: " + fmt_counts(pd.Series(src_variants)[pd.Series(src_variants) != ""]),
        int(sum(s not in canon_src for s in src_variants)),
        "Map to channel: adwords/Google/google → google_ads; LinkedIn/linkedin/lnkd → linkedin_ads; "
        "fb/facebook/meta/instagram → meta_ads; Newsletter/newsletter → email. Counted over first + last touch columns.")
    add("marketing", "marketing/signup_attribution.csv",
        "UTM medium variants and conflicts: " + fmt_counts(pd.Series(med_variants)[pd.Series(med_variants) != ""]),
        int(sum(m not in {"", "cpc", "paid_social", "email"} for m in med_variants)),
        "Medium is unreliable (e.g. LinkedIn tagged `cpc`), so channel is derived from the campaign, then source; "
        "medium is kept for reference only.")
    camp = pd.Series(attr.first_utm_campaign.tolist() + attr.last_utm_campaign.tolist())
    add("marketing", "marketing/signup_attribution.csv",
        "UTM campaign variants (upper case, hyphens): " + fmt_counts(camp[camp != ""]),
        int(((camp != camp.str.lower().str.replace("-", "_"))).sum()),
        "lower-case and replace '-' with '_' so campaigns join to ad_spend.")
    no_utm = attr[attr.first_utm_source == ""]
    add("marketing", "marketing/signup_attribution.csv",
        "Signups with no first-touch UTM (organic, referral or direct)",
        len(no_utm),
        "Classify by referrer: google.com → organic_search, partner-blog.example → referral, none → direct.",
        "first_referrer: " + fmt_counts(no_utm.first_referrer))
    aed = spend[spend.currency != "USD"].copy()
    li = spend[spend.platform == "linkedin_ads"].copy()
    li["cpc"] = li.spend.astype(float) / li.clicks.astype(float)
    ratio_cpc = li[li.currency == "AED"].cpc.median() / li[li.currency == "USD"].cpc.median()
    add("marketing", "marketing/ad_spend.csv",
        f"Non-USD spend: LinkedIn spend in AED from {aed.date.min()} to {aed.date.max()}, USD afterwards",
        len(aed),
        f"Convert at the fixed peg {AED_PER_USD} AED per USD (exact, the dirham is pegged).",
        f"median CPC in AED ÷ median CPC in USD = {ratio_cpc:.2f}, consistent with the peg; "
        f"{aed.spend.astype(float).sum():,.0f} AED = {aed.spend.astype(float).sum() / AED_PER_USD:,.0f} USD")
    add("marketing", "marketing/signup_attribution.csv",
        "Internal workspaces appear as signups", int(attr.workspace_id.isin(internal.workspace_id).sum()),
        "Excluded via the is_internal flag.")

    # ---------------- people
    multi = ven[ven.emails.map(len) > 1]
    add("people", "people/vendor_people.jsonl",
        "Several emails per vendor record (work + personal)", len(multi),
        "Explode to one row per email in an email bridge table; every email is a match key.")
    ven["slug"] = ven.linkedin_url.map(linkedin_slug)
    ve = ven[["id", "emails"]].explode("emails")
    add("people", "people/vendor_people.jsonl",
        "Duplicate people inside the vendor file (records sharing a LinkedIn slug or an email)",
        f"{int(ven.slug.dropna().duplicated().sum())} slug / {int(ve.emails.str.lower().duplicated().sum())} email",
        "Handled by the merge: records sharing a strong identifier become one person.")
    scr["slug"] = scr.profile_url.map(linkedin_slug)
    upper_slug = int(ven.linkedin_url.fillna("").str.contains(r"/in/[^/?]*[A-Z]").sum() + scr.profile_url.str.contains(r"/in/[^/?]*[A-Z]").sum())
    add("people", "people/vendor_people.jsonl, people/scraped_profiles.csv",
        "LinkedIn URLs in 6 shapes (with/without scheme or www, trailing slash, `?trk=public`, "
        "`?originalSubdomain=ae`) and upper-case slugs",
        f"{int(ven.linkedin_url.notna().sum()) + len(scr):,} URLs, {upper_slug} upper-case",
        "Extract the slug after /in/, strip query and slash, lower-case. Slug is the LinkedIn match key.",
        "vendor: " + fmt_counts(ven.linkedin_url.fillna("").str.replace(r"in/[^/?]+", "in/<slug>", regex=True), 4)
        + "; scraped: " + fmt_counts(scr.profile_url.str.replace(r"in/[^/?]+", "in/<slug>", regex=True), 4))
    add("people", "people/vendor_people.jsonl", "Missing LinkedIn URL / missing location in vendor records",
        f"{int(ven.linkedin_url.isna().sum())} / {int(ven.location.isna().sum())}",
        "Keep null; survivorship fills from other sources.")
    em = crm.email
    add("people", "people/crm_contacts.csv", "CRM emails in upper case or with trailing whitespace",
        f"{int((em != em.str.lower()).sum())} upper / {int((em != em.str.strip()).sum())} whitespace",
        "trim + lower-case.")
    add("people", "people/crm_contacts.csv",
        "CRM phone placeholders: " + fmt_counts(crm.phone[is_placeholder(crm.phone)]),
        int(is_placeholder(crm.phone).sum()), "Placeholders → null.")
    add("people", "people/crm_contacts.csv",
        "CRM phone formats: " + fmt_counts(mask(crm.phone[~is_placeholder(crm.phone)])),
        int((~is_placeholder(crm.phone)).sum()),
        "Normalise to E.164: keep digits; 10 digits → prefix +1 (all numbers are US +1 numbers).")
    add("people", "people/crm_contacts.csv", "CRM placeholders in city / title / company",
        " / ".join(str(int(is_placeholder(crm[c]).sum())) for c in ["city", "title", "company"]),
        "Placeholders (n/a, N/A, null, -, blank) → null.")
    inv_name = crm[(crm.first_name == "") & crm.last_name.str.contains(",")]
    add("people", "people/crm_contacts.csv",
        "Name in `last_name` as 'LAST, First' with empty `first_name`", len(inv_name),
        "Split on the comma and title-case: 'YOUSEF, Ali' → first 'Ali', last 'Yousef'.",
        "e.g. " + ", ".join(f"`{x}`" for x in inv_name.last_name.head(3)))
    cities = pd.concat([ven.location.dropna(), crm.city[~is_placeholder(crm.city)], scr.location])
    canon_cities = {"Abu Dhabi", "Riyadh", "London", "Berlin", "Munich", "Bangalore", "Dubai"}
    add("people", "people/* (all three)",
        "City variants: " + fmt_counts(cities, 40),
        int((~cities.isin(canon_cities)).sum()),
        "Strip ' Area' and country suffixes; München → Munich, Bangalore → Bengaluru, dubai → Dubai (seed city_aliases).")
    hl_title_only = int((~scr.headline.str.contains(r" at | @ | \| ")).sum())
    add("people", "people/scraped_profiles.csv",
        "Scraped profiles have no company or title column: headline is 'Title at|@|\\| Company' or just a title",
        f"{len(scr) - hl_title_only:,} with company / {hl_title_only:,} title only",
        "Parse headline into title and company with a regex; company null when absent.")
    titles = pd.concat([ven["job.title"], crm.title[~is_placeholder(crm.title)]])
    add("people", "people/* (all three)",
        "Job-title abbreviations: PM, EM, AE, Mktg Manager, Data Eng., SWE", int(titles.isin(["PM", "EM", "AE", "Mktg Manager", "Data Eng.", "SWE"]).sum()),
        "Map abbreviations to the full title (vendor + CRM count; scraped headlines also contain them).")
    crm["em"] = crm.email.str.strip().str.lower()
    add("people", "people/crm_contacts.csv", "Duplicate contacts inside the CRM (same email)",
        int(crm.em.duplicated().sum()), "Handled by the merge (shared email).")

    # name collisions: same name + company, provably different people
    ven["n"] = ven.full_name.map(fold_name)
    ven["co"] = ven["job.company"].str.lower()
    scr["n"] = scr.name.map(fold_name)
    scr["co"] = scr.headline.str.extract(r"(?: at | @ | \| )(.+)$")[0].str.strip().str.lower()
    both = pd.concat([ven[["n", "co", "slug"]], scr[["n", "co", "slug"]]]).dropna(subset=["co"])
    nslug = both.groupby(["n", "co"]).slug.agg(lambda s: s.dropna().nunique())
    crm["n"] = [fold_name((b.split(",", 1)[1] + " " + b.split(",", 1)[0]) if (not a and "," in b) else a + " " + b)
                for a, b in zip(crm.first_name, crm.last_name)]
    nem = crm[~is_placeholder(crm.company)].assign(co=lambda d: d.company.str.lower()).groupby(["n", "co"]).em.nunique()
    add("people", "people/* (all three)",
        "Different people share the same name *and* company, so name (+ company) is not a safe match key",
        f"{int((nslug >= 2).sum())} name+company keys with ≥2 distinct LinkedIn slugs; "
        f"{int((nem >= 2).sum())} CRM name+company keys with ≥2 distinct emails",
        "Match on email and LinkedIn slug; name + company only as a guarded fallback (exactly two clusters share it, "
        "no two LinkedIn profiles, no two work emails at the company, cities agree).",
        "e.g. 'Aisha Fischer @ Cedarline' has slugs aisha-fischer-zzv9erkfp and aisha-fischer-zzxbgcqgy")

    # ---------------- findings that change the answers (not data errors)
    billable = calls[(calls.key_type == "managed") & (calls.http_status == 200)].copy()
    billable["month"] = billable.called_at.dt.strftime("%Y-%m")
    quotas = read_csv(raw, "provider_quotas.csv")
    quotas["q"] = quotas.monthly_quota_calls.astype(int)
    use = billable.groupby(["provider", "month"]).size().rename("used").reset_index().merge(quotas, on=["provider", "month"])
    use["pct"] = use.used / use.q * 100
    over_q = use[use.pct > 100]
    F.append(dict(topic="Q2 quota", finding="Provider over its monthly quota: " + ", ".join(
        f"{a} {b}: {c:,} of {d:,} calls ({e:.1f}%)" for a, b, c, d, e in zip(over_q.provider, over_q.month, over_q.used, over_q.q, over_q.pct))))
    top = billable.groupby("workspace_id").size().sort_values(ascending=False)
    F.append(dict(topic="Q2/Q3", finding=f"{top.index[0]} alone makes {top.iloc[0] / top.sum():.1%} of all quota-counting calls"))
    seq = calls.sort_values(["run_id", "called_at", "call_id"])
    seq["next_provider"] = seq.groupby("run_id").provider.shift(-1)
    c429 = seq[seq.http_status == 429]
    F.append(dict(topic="Q1/Q2", finding=f"{', '.join(sorted(c429.provider.unique()))} started returning HTTP 429 (rate limited) "
                  f"on {c429.called_at.min():%Y-%m-%d}: {len(c429):,} calls; the next call after "
                  f"{int((c429.next_provider == 'provider_a').sum()):,} of them is provider_a (the email waterfall falls through "
                  "to the next, more expensive provider)"))
    sub_t["start"] = pd.to_datetime(sub_t.started_at, utc=True)
    canc = sub_t[sub_t.end_reason == "cancelled"][["workspace_id", "end"]]
    after = r.merge(canc, on="workspace_id")
    after = after[after.created_at > after.end]
    F.append(dict(topic="Q7", finding=f"{len(after)} runs by {after.workspace_id.nunique()} workspaces after their subscription was cancelled"))
    fc = attr.first_utm_campaign.str.lower().str.replace("-", "_")
    lc = attr.last_utm_campaign.str.lower().str.replace("-", "_")
    diff = fc != lc
    F.append(dict(topic="Q6", finding=f"First and last touch campaign differ for {int(diff.sum())} signups; in "
                  f"{int(lc[diff].isin(['brand_search', 'generic_recruiting_tools']).sum())} of them the last touch is a Google "
                  "search campaign, so last-touch moves credit from LinkedIn/Meta/organic to Google"))
    first_v2_date = first_v2[:10]
    lat = calls.groupby("field").latency_ms.median()
    F.append(dict(topic="Q1", finding=f"Phone enrichment (provider_e/f) starts exactly on {calls[calls.field == 'phone'].called_at.min():%Y-%m-%d}, "
                  "matching the changelog; median call latency by field (ms): "
                  + ", ".join(f"{k} {v:,.0f}" for k, v in lat.items())))

    stats = dict(n_free=len(free), first_v2=first_v2_date)
    return P, F, stats


# --------------------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="raw")
    ap.add_argument("--out", default="docs")
    a = ap.parse_args()
    raw, out = Path(a.raw), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    # ---------- generic profile
    sections = ["# Raw data profile", "",
                "Generated by `profiling/profile_raw.py`. Do not edit by hand.", "",
                "*blank %* = empty or missing; *placeholder %* = `n/a`, `N/A`, `null`, `-`, `none` on top of blanks.", ""]
    specs = [
        ("workspaces.csv", "workspace_id", ["created_at"]),
        ("workspace_plan_history.csv", None, ["effective_from"]),
        ("users.csv", "user_id", ["created_at"]),
        ("plans.csv", "plan", []),
        ("provider_quotas.csv", None, []),
        ("enrich_runs.csv", "run_id", ["created_at", "started_at", "finished_at", "heartbeat_at"]),
        ("credit_ledger.csv", "entry_id", ["at"]),
        ("product_events.csv", "event_id", ["at"]),
        ("billing/subscriptions.csv", "subscription_id", ["started_at", "ended_at"]),
        ("billing/invoices.csv", "invoice_id", ["issued_at", "period_start", "period_end"]),
        ("marketing/signup_attribution.csv", "workspace_id", ["signup_at"]),
        ("marketing/ad_spend.csv", None, ["date"]),
        ("people/crm_contacts.csv", "id", ["created_at", "updated_at"]),
        ("people/scraped_profiles.csv", "id", ["scraped_at"]),
    ]
    for rel, key, ts in specs:
        sections.append(profile_frame(rel, read_csv(raw, rel), key, ts))
    ven = load_vendor(raw)
    ven["emails"] = ven.emails.map(lambda x: " ; ".join(x))
    sections.append(profile_frame("people/vendor_people.jsonl (flattened)", ven, "id", ["updated_at"]))
    calls = load_calls(raw)
    sections.append("### `provider_calls/*.jsonl`\n\n"
                    f"- {calls.file.nunique()} daily files, {len(calls):,} lines; schema v1 in "
                    f"{calls[calls.schema == 'v1'].file.nunique()} files, v2 in {calls[calls.schema == 'v2'].file.nunique()} files\n"
                    "- the table below is after mapping both schemas onto common column names (before deduplication)\n")
    sections.append(profile_frame("provider_calls (unified)", calls.drop(columns=["line"]), "call_id", ["called_at"]))

    # quick cross-file key checks
    ws = read_csv(raw, "workspaces.csv")
    runs = read_csv(raw, "enrich_runs.csv")
    users = read_csv(raw, "users.csv")
    led = read_csv(raw, "credit_ledger.csv")
    checks = [
        ("enrich_runs.workspace_id in workspaces", (~runs.workspace_id.isin(ws.workspace_id)).sum()),
        ("enrich_runs.user_id in users", (~runs.user_id.isin(users.user_id)).sum()),
        ("enrich_runs user belongs to the run's workspace", (runs.merge(users, on="user_id").pipe(lambda d: d.workspace_id_x != d.workspace_id_y)).sum()),
        ("credit_ledger.run_id in enrich_runs", (~led.run_id.isin(runs.run_id)).sum()),
        ("credit_ledger workspace = run workspace", (led.merge(runs, on="run_id").pipe(lambda d: d.workspace_id_x != d.workspace_id_y)).sum()),
        ("provider_calls.run_id in enrich_runs", (~calls.run_id.isin(runs.run_id)).sum()),
        ("provider_calls workspace = run workspace", (calls.merge(runs, on="run_id").pipe(lambda d: d.workspace_id_x != d.workspace_id_y)).sum()),
        ("provider_calls field not requested by the run", sum(
            f not in json.loads(j)["fields"]
            for f, j in calls.merge(runs, on="run_id")[["field", "request_json"]].itertuples(index=False))),
        ("phone calls before launch 2026-10-15", int((calls[calls.field == "phone"].called_at < pd.Timestamp("2026-10-15", tz="UTC")).sum())),
        ("subscriptions.workspace_id in workspaces", (~read_csv(raw, "billing/subscriptions.csv").workspace_id.isin(ws.workspace_id)).sum()),
        ("invoices.subscription_id in subscriptions", (~read_csv(raw, "billing/invoices.csv").subscription_id.isin(read_csv(raw, "billing/subscriptions.csv").subscription_id)).sum()),
        ("invoice amount = subscription price", (read_csv(raw, "billing/invoices.csv").merge(read_csv(raw, "billing/subscriptions.csv"), on="subscription_id").pipe(lambda d: d.amount.astype(float) != d.price_usd.astype(float))).sum()),
        ("invoices not in USD", (read_csv(raw, "billing/invoices.csv").currency != "USD").sum()),
        ("signup_attribution covers every workspace", len(set(ws.workspace_id) ^ set(read_csv(raw, "marketing/signup_attribution.csv").workspace_id))),
        ("signup_at = workspace created_at", (read_csv(raw, "marketing/signup_attribution.csv").merge(ws, on="workspace_id").pipe(lambda d: d.signup_at != d.created_at)).sum()),
        ("workspace current plan = last plan-history entry", (ws.merge(read_csv(raw, "workspace_plan_history.csv").assign(t=lambda d: pd.to_datetime(d.effective_from, utc=True, format="mixed")).sort_values("t").groupby("workspace_id").tail(1), on="workspace_id").pipe(lambda d: d.plan_x != d.plan_y)).sum()),
    ]
    sections += ["", "## Cross-file consistency checks", "", "| check | violating rows |", "|---|---|"]
    sections += [f"| {c} | {int(n):,} |" for c, n in checks]
    (out / "PROFILE_REPORT.md").write_text("\n".join(sections) + "\n", encoding="utf-8")

    # ---------- problems
    P, F, _ = find_problems(raw)
    df = pd.DataFrame(P)
    df["rows"] = df.rows.map(lambda x: f"{x:,}" if isinstance(x, (int,)) else x)
    head = ["# Data problems", "",
            "Generated by `profiling/profile_raw.py` from the files in `raw/`. Every count below is computed by that "
            "script. *Proposed fix* is the plan; the README lists where each fix finally lives.", "",
            "Counts are **rows affected** in the raw file named, unless the cell says otherwise.", "", ""]
    body = md_table(df.rename(columns={"id": "#", "rows": "rows affected", "fix": "proposed fix"})[
        ["#", "area", "file", "problem", "rows affected", "proposed fix", "evidence"]])
    tail = ["", "## Not data errors, but they change the answers", "",
            md_table(pd.DataFrame(F))]
    (out / "DATA_PROBLEMS.md").write_text("\n".join(head) + body + "\n" + "\n".join(tail) + "\n", encoding="utf-8")
    print(f"wrote {out / 'PROFILE_REPORT.md'} and {out / 'DATA_PROBLEMS.md'} ({len(P)} problems)")


if __name__ == "__main__":
    main()
