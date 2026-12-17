"""Draw the answer charts into docs/charts/ from pipeline.analysis results.

Static PNGs for the README (GitHub renders them inline). Design rules applied throughout:
  * the title states the finding; the subtitle says what is measured and what is excluded;
    a source line names the mart and the time window
  * one y-axis per chart; thin marks; solid hairline grid; recessive axes
  * categorical colours in a fixed slot order (blue, orange, aqua), never more than three
    series; "highlight one, grey the rest" where the story is one entity
  * polarity (money in vs out) uses the blue <-> red diverging pair; status red only where
    it means failure ("never finished"), always labelled
  * text is always in text inks, never in a series colour
  * PNG metadata stripped so the files are byte-identical on every rebuild
"""
from __future__ import annotations

import logging
import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from pipeline import analysis  # noqa: E402
from pipeline.config import CHARTS_DIR  # noqa: E402

log = logging.getLogger(__name__)

# validated reference palette (light mode, white surface)
SURFACE, INK, INK2 = "#ffffff", "#191919", "#666666"
GRID, AXIS = "#e7e7e7", "#c2c2c2"
SLOT = ["#257de0", "#f47230", "#00b894"]           # categorical slots 1-3, fixed order
MUTED = "#c9c9c9"                                   # de-emphasised marks
BLUE_RAMP = ["#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]  # ordinal, validated (--ordinal)
NEG = "#ec4647"                                     # diverging negative pole (red)
CRITICAL = "#dc3c3d"                                # status: failure

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "text.color": INK,
    "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "axes.titlelocation": "left",
    "xtick.color": INK2, "ytick.color": INK2, "xtick.labelsize": 9, "ytick.labelsize": 9,
    "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.8,
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "legend.frameon": False,
    "legend.fontsize": 9, "svg.hashsalt": "hyreflow",
})


def new(figsize=(9, 4.8)):
    fig, ax = plt.subplots(figsize=figsize)
    return fig, ax


def frame(fig, ax, title: str, subtitle: str, source: str, grid_axis: str = "y") -> None:
    """Title (the finding), subtitle (what is measured), source line; wrapped to the figure width."""
    height_in = fig.get_figheight()
    t_lines = textwrap.wrap(title, 80)
    s_lines = textwrap.wrap(subtitle, 118)
    t_h = len(t_lines) * 13 * 1.3 / 72 / height_in      # line height as a fraction of the figure
    s_h = len(s_lines) * 9.5 * 1.35 / 72 / height_in
    top = 0.975
    fig.text(0.02, top, "\n".join(t_lines), ha="left", va="top", fontsize=13, fontweight="bold",
             color=INK, linespacing=1.3)
    fig.text(0.02, top - t_h - 0.012, "\n".join(s_lines), ha="left", va="top", fontsize=9.5, color=INK2,
             linespacing=1.35)
    fig.text(0.02, 0.015, "Source: " + source, ha="left", fontsize=8, color=INK2)
    header = t_h + s_h + 0.06
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.spines["left"].set_visible(grid_axis != "y")
    if grid_axis == "x":
        ax.spines["left"].set_color(AXIS)
        ax.spines["bottom"].set_visible(False)
    ax.tick_params(length=0)
    fig.tight_layout(rect=(0, 0.04, 1, top - header))


def save(fig, name: str) -> str:
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    path = CHARTS_DIR / name
    fig.savefig(path, dpi=150, metadata={"Software": None})
    plt.close(fig)
    return str(path)


def money(v: float) -> str:
    return f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}"


PCT = matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.0f}%")
USD = matplotlib.ticker.FuncFormatter(lambda v, _: money(v))
USD_K = matplotlib.ticker.FuncFormatter(lambda v, _: ("-" if v < 0 else "") + f"${abs(v) / 1000:.0f}k")


# --------------------------------------------------------------------------- Q1
def q1_queue_by_hour(A) -> str:
    d = A["q1"]["by_hour"]
    fig, ax = new()
    ax.axvspan(6.5, 10.5, color="#f3f3f3", zorder=0)
    ax.text(8.5, 0.97, "07-11 UTC", transform=ax.get_xaxis_transform(), ha="center", va="top",
            fontsize=8.5, color=INK2)
    for i, (dt, label) in enumerate([("weekday", "Weekdays"), ("weekend", "Weekends")]):
        s = d[d.day_type == dt].sort_values("hour")
        ax.plot(s.hour, s.p50_queue, color=SLOT[i], linewidth=2, solid_capstyle="round")
    wk = d[(d.day_type == "weekday") & d.hour.between(7, 10)]
    pk = wk.loc[wk.p50_queue.idxmax()]
    ax.text(pk.hour + 0.4, pk.p50_queue, f"Weekdays (peak {pk.p50_queue:.0f} s at {int(pk.hour):02d}:00)",
            fontsize=9, color=INK, va="center")
    we = d[(d.day_type == "weekend") & d.hour.between(7, 10)].p50_queue.max()
    ax.text(8.5, we + 12, "Weekends", fontsize=9, color=INK, ha="center", va="bottom")
    ax.set_xlim(0, 23.5)
    ax.set_xticks(range(0, 24, 3), [f"{h:02d}:00" for h in range(0, 24, 3)])
    ax.set_ylabel("Median queue wait (seconds)")
    seg = A["q1"]["segments"].set_index("segment")
    frame(fig, ax, f"Runs only queue on weekday mornings: median queue goes from "
          f"{seg.loc['All other times'].p50_queue:.0f} s to {seg.loc['Weekday 07-11 UTC'].p50_queue:.0f} s",
          "Median seconds from submit to pick-up by hour of submission (UTC). Executed, first-attempt runs; "
          "free repeats, re-queues and internal workspaces excluded.",
          "marts.fct_enrich_runs, 1 Sep - 30 Nov 2026")
    return save(fig, "q1_queue_by_hour.png")


def q1_wait_distribution(A) -> str:
    s = A["q1"]["segments"]
    buckets = [("under_30s", "< 30 s"), ("s30_to_2m", "30 s - 2 min"), ("m2_to_10m", "2 - 10 min"),
               ("over_10m", "> 10 min"), ("never_finished", "never finished")]
    colors = BLUE_RAMP + [CRITICAL]
    fig, ax = new((9, 4.2))
    rows = list(s.itertuples())[::-1]
    for y, r in enumerate(rows):
        left = 0.0
        total = r.runs
        for (col, _), c in zip(buckets, colors):
            w = 100.0 * getattr(r, col) / total
            if w <= 0:
                continue
            ax.barh(y, w, left=left, height=0.55, color=c, edgecolor=SURFACE, linewidth=2)
            if w >= 7:
                ax.text(left + w / 2, y, f"{w:.0f}%", ha="center", va="center", fontsize=8.5,
                        color="#ffffff" if c not in (BLUE_RAMP[0],) else INK)
            left += w
    ax.set_yticks(range(len(rows)), [f"{r.segment}\n{r.runs:,} runs ({r.pct_of_runs:.0f}%)" for r in rows])
    ax.set_xlim(0, 100)
    ax.set_xticks([0, 25, 50, 75, 100], ["0%", "25%", "50%", "75%", "100%"])
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in colors]
    ax.legend(handles, [b[1] for b in buckets], ncol=5, loc="lower left", bbox_to_anchor=(0, 1.0),
              handlelength=1, columnspacing=1.2)
    o, p = s.set_index("segment").loc["All other times"], s.set_index("segment").loc["Weekday 07-11 UTC"]
    frame(fig, ax, f"Off-peak, {100 * (o.under_30s + o.s30_to_2m) / o.runs:.0f}% of runs finish within 2 minutes; "
          f"in the weekday rush, {100 * (p.m2_to_10m + p.over_10m) / p.runs:.0f}% take longer",
          "Total wait (submit -> result) per executed run. Re-queued = a worker died and the run was retried. "
          "Free repeats and internal workspaces excluded.",
          "marts.fct_enrich_runs, 1 Sep - 30 Nov 2026", grid_axis="x")
    return save(fig, "q1_wait_distribution.png")


# --------------------------------------------------------------------------- Q2
def q2_quota_eaters(A) -> str:
    d = A["q2"]["eaters"].head(10).iloc[::-1]
    fig, ax = new()
    colors = [SLOT[0] if w == "ws_014" else (SLOT[1] if i else MUTED) for w, i in zip(d.workspace_id, d.is_internal)]
    ax.barh(range(len(d)), d.pct, height=0.6, color=colors, edgecolor=SURFACE, linewidth=2)
    for y, (p, n) in enumerate(zip(d.pct, d.quota_calls)):
        ax.text(p + 0.5, y, f"{p:.1f}%  ({n:,.0f})", va="center", fontsize=8.5, color=INK)
    ax.set_yticks(range(len(d)), [f"{n} ({w})" for n, w in zip(d.workspace_name, d.workspace_id)])
    ax.set_xlim(0, d.pct.max() * 1.25)
    ax.xaxis.set_major_formatter(PCT)
    ax.set_xlabel("Share of all quota-counting calls in November 2026")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in (SLOT[0], SLOT[1], MUTED)]
    ax.legend(handles, ["largest customer", "internal / test workspace", "other customers"],
              loc="lower right")
    top = A["q2"]["eaters"].iloc[0]
    frame(fig, ax, f"One customer, {top.workspace_name}, makes {top.pct:.0f}% of the calls that count against quota",
          "Top 10 workspaces by calls with our keys returning HTTP 200 (hit or miss), all providers, November 2026.",
          "marts.agg_quota_by_workspace", grid_axis="x")
    return save(fig, "q2_quota_eaters.png")


def q2_forecast(A) -> str:
    d = A["q2"]["forecast"].iloc[::-1].reset_index(drop=True)
    fig, ax = new()
    series = [("nov_pct_of_quota", "November actual"), ("dec_pct_flat", "December at November's pace"),
              ("dec_pct_trend", "December on 8-week trend")]
    h = 0.26
    for i, (col, label) in enumerate(series):
        ax.barh(np.arange(len(d)) + (1 - i) * h, d[col], height=h, color=SLOT[i], label=label,
                edgecolor=SURFACE, linewidth=1.5)
    ax.axvline(100, color=INK, linewidth=1)
    ax.text(101, -0.55, "monthly quota", fontsize=8.5, color=INK, va="bottom")
    e = d[d.provider == "provider_e"].iloc[0]
    ye = d.index[d.provider == "provider_e"][0]
    ax.text(e.dec_pct_flat + 2, ye, f"{e.dec_pct_flat:.0f}% -> over quota {e.run_out_date_flat:%-d Dec}",
            va="center", fontsize=8.5, color=INK)
    ax.set_yticks(range(len(d)), [f"{p}" + ("  (phone)" if p in ("provider_e", "provider_f") else "")
                                   for p in d.provider])
    ax.set_xlim(0, 140)
    ax.set_xticks([0, 25, 50, 75, 100, 125], ["0%", "25%", "50%", "75%", "100%", "125%"])
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3, handlelength=1)
    frame(fig, ax, f"Only the phone provider goes over quota: provider_e did on {e.nov_quota_exceeded_on:%-d Nov} "
          f"and will by {e.run_out_date_flat:%-d Dec}",
          "Quota-counting calls as % of the monthly quota. Pace = last 28 days' daily average x 31; "
          "trend = straight line through the last 8 weeks.",
          "marts.agg_quota_forecast", grid_axis="x")
    return save(fig, "q2_forecast.png")


# --------------------------------------------------------------------------- Q3
def q3_margin_by_plan_field(A) -> str:
    d = A["q3"]["by_plan_field"]
    d = d[d.plan != "free"]
    fields = ["email", "linkedin", "company", "phone"]
    plans = ["starter", "growth", "scale"]
    fig, ax = new()
    h = 0.26
    for i, p in enumerate(plans):
        vals = [float(d[(d.plan == p) & (d.field == f)].margin_usd.sum()) for f in fields]
        ys = np.arange(len(fields))[::-1] + (1 - i) * h
        ax.barh(ys, vals, height=h, color=SLOT[i], label=f"{p} plan", edgecolor=SURFACE, linewidth=1.5)
        for y, v, f in zip(ys, vals, fields):
            if f == "phone":
                ax.text(v + (8 if v >= 0 else -8), y, money(v), va="center", ha="left" if v >= 0 else "right",
                        fontsize=8.5, color=INK)
    ax.axvline(0, color=INK, linewidth=1)
    ax.set_yticks(range(len(fields))[::-1], ["Email", "LinkedIn", "Company", "Phone"])
    ax.set_xlim(-480, 380)
    ax.xaxis.set_major_formatter(USD)
    ax.set_xlabel("Credit revenue minus provider cost, USD (1 Sep - 30 Nov 2026)")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3, handlelength=1)
    frame(fig, ax, "Phone enrichment loses money on the Scale and Growth plans",
          "Per field and plan: credits earned x plan price per credit, minus what providers charged for the calls. "
          "Our keys only; internal excluded.",
          "marts.fct_provider_calls joined to marts.fct_enrich_runs", grid_axis="x")
    return save(fig, "q3_margin_by_plan_field.png")


def q3_top_cost(A) -> str:
    d = A["q3"]["top_cost"].iloc[::-1].reset_index(drop=True)
    fig, ax = new()
    ys = np.arange(len(d))
    ax.hlines(ys, d.cost, d.revenue, color=GRID, linewidth=3)
    ax.scatter(d.revenue, ys, s=60, color=SLOT[0], zorder=3, edgecolor=SURFACE, linewidth=2, label="revenue")
    ax.scatter(d.cost, ys, s=60, color=SLOT[1], zorder=3, edgecolor=SURFACE, linewidth=2, label="provider cost")
    for y, r in d.iterrows():
        ax.text(r.revenue + 60, y, f"cost = {r.cost_pct_of_revenue:.0f}% of revenue", va="center", fontsize=8.5,
                color=INK)
    ax.set_yticks(ys, [f"{n} ({p})" for n, p in zip(d.workspace_name, d.current_plan)])
    ax.set_xlim(0, d.revenue.max() * 1.45)
    ax.xaxis.set_major_formatter(USD)
    ax.set_xlabel("USD, 1 Sep - 30 Nov 2026")
    ax.legend(loc="lower right")
    frame(fig, ax, f"Every paying customer covers its provider costs; the heaviest spends "
          f"{d.cost_pct_of_revenue.max():.0f}% of revenue on them",
          "The 10 paying customers with the highest provider cost: revenue (subscription as earned + usage credits) "
          "vs provider fees.",
          "marts.fct_workspace_monthly", grid_axis="x")
    return save(fig, "q3_top_cost.png")


# --------------------------------------------------------------------------- Q4
def q4_mrr(A) -> str:
    d = A["q4"]["mrr"]
    d = d[d.mrr > 0]
    d = d.reset_index(drop=True)
    fig, ax = new()
    x = np.arange(len(d))
    ax.bar(x, d.mrr, width=0.55, color=SLOT[0], edgecolor=SURFACE, linewidth=2)
    for xi, v, n in zip(x, d.mrr, d.paying_workspaces):
        ax.text(xi, v + 250, f"${v:,.0f}\n{n} paying", ha="center", va="bottom", fontsize=8.5, color=INK)
    churn = A["q4"]["churn"]
    ax.text(x[-1] + 0.34, d.mrr.iloc[-1] / 2,
            f"{churn['cancellations']} cancellations\n{churn['first_cancel']:%-d}-{churn['last_cancel']:%-d Nov}",
            ha="left", va="center", fontsize=8.5, color=INK)
    ax.set_xticks(x, d.month)
    ax.set_xlim(-0.5, len(d) + 0.6)
    ax.set_ylim(0, d.mrr.max() * 1.25)
    ax.set_ylabel("MRR at month end (USD)")
    ax.yaxis.set_major_formatter(USD_K)
    pk, last = d.mrr.max(), d.mrr.iloc[-1]
    frame(fig, ax, f"MRR grew every month to ${pk / 1000:.1f}k in October, then fell {(pk - last) / pk:.0%} in November",
          "Monthly recurring revenue at the last instant of each month: active subscriptions, annual plans / 12. "
          "Usage credits not included.",
          "marts.agg_mrr_movements")
    return save(fig, "q4_mrr.png")


def q4_weekly_runs(A) -> str:
    d = A["q4"]["weekly"]
    cohorts = ["Paying at 30 Nov", "Cancelled in Nov", "Free"]
    fig, ax = new()
    for i, c in enumerate(cohorts):
        s = d[d.cohort == c].sort_values("week")
        wk = pd.to_datetime(s.week)
        ax.plot(wk, s.runs, color=SLOT[i], linewidth=2, solid_capstyle="round")
        if i == 0:   # paying: label under the line, where the chart is empty
            at = s[wk == pd.Timestamp("2026-10-19")].runs.iloc[0]
            ax.text(pd.Timestamp("2026-10-19"), at - 30, c, va="top", ha="center", fontsize=9, color=INK)
        else:
            at = s[wk == pd.Timestamp("2026-09-28")].runs.iloc[0]
            ax.text(pd.Timestamp("2026-09-28"), at + 22, c, va="bottom", ha="center", fontsize=9, color=INK)
    ax.set_xlim(pd.Timestamp("2026-08-29"), pd.Timestamp("2026-11-27"))
    ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%-d %b"))
    ax.set_ylabel("Executed runs per week")
    ax.set_ylim(0, None)
    ret = A["q4"]["retained"]
    frame(fig, ax, f"Customers who stayed grew their usage {ret['runs_nov'] / ret['runs_sep']:.1f}x (Sep to Nov); "
          "those who left had flat usage, then left at once",
          "Executed enrichment runs per week (free repeats excluded) by where the workspace stands on 30 Nov. "
          "First week starts 1 Sep.",
          "marts.fct_enrich_runs, marts.dim_workspaces")
    return save(fig, "q4_weekly_runs.png")


# --------------------------------------------------------------------------- Q5
def q5_overlap(A) -> str:
    d = A["q5"]["overlap"].iloc[::-1]
    t = A["q5"]["totals"]
    fig, ax = new()
    ax.barh(range(len(d)), d.people, height=0.6, color=SLOT[0], edgecolor=SURFACE, linewidth=2)
    for y, v in enumerate(d.people):
        ax.text(v + 8, y, f"{v:,}", va="center", fontsize=8.5, color=INK)
    ax.set_yticks(range(len(d)), d.found_in)
    ax.set_xlim(0, d.people.max() * 1.15)
    ax.set_xlabel("Unique people")
    frame(fig, ax, f"{t['records']:,} records are {t['people']:,} unique people; "
          f"{A['q5']['only_here'].people_only_in_this_source.sum():,} are only in one source",
          "Unique people by the sources they were found in, after the merge (email, LinkedIn, guarded name + company).",
          "marts.dim_people", grid_axis="x")
    return save(fig, "q5_overlap.png")


def q5_fill(A) -> str:
    d = A["q5"]["fields"]
    fields = ["work_email", "linkedin", "phone", "title", "company", "city"]
    labels = ["Work email", "LinkedIn", "Phone", "Title", "Company", "City"]
    sources = [("vendor", "vendor"), ("crm", "CRM"), ("scraped", "scraped")]
    fig, ax = new()
    h = 0.26
    for i, (s, label) in enumerate(sources):
        vals = [float(d[(d.source == s) & (d.field == f)].fill_pct.sum()) for f in fields]
        ys = np.arange(len(fields))[::-1] + (1 - i) * h
        ax.barh(ys, vals, height=h, color=SLOT[i], label=label, edgecolor=SURFACE, linewidth=1.5)
        for y, v in zip(ys, vals):
            if v == 0:
                ax.text(1, y, f"{label}: none", va="center", fontsize=8, color=INK2)
    ax.set_yticks(range(len(fields))[::-1], labels)
    ax.set_xlim(0, 100)
    ax.set_xticks([0, 25, 50, 75, 100], ["0%", "25%", "50%", "75%", "100%"])
    ax.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=3)
    frame(fig, ax, "Each source owns a field: CRM has phones, scraped has LinkedIn, vendor has emails",
          "Share of each source's records that carry the field (after cleaning; placeholders count as empty).",
          "marts.agg_people_sources", grid_axis="x")
    return save(fig, "q5_fill.png")


# --------------------------------------------------------------------------- Q6
def q6_channels(A) -> str:
    d = A["q6"]["channels"]
    d = d[d.attribution_model == "first_touch"].sort_values(["paying_customers", "signups"]).reset_index(drop=True)
    fig, ax = new()
    h = 0.36
    ys = np.arange(len(d))
    ax.barh(ys + h / 2, d.signups, height=h, color=SLOT[0], label="signups", edgecolor=SURFACE, linewidth=1.5)
    ax.barh(ys - h / 2, d.paying_customers, height=h, color=SLOT[1], label="paid at least one invoice",
            edgecolor=SURFACE, linewidth=1.5)
    for y, r in d.iterrows():
        ax.text(max(r.signups, r.paying_customers) + 0.4, y, f"{r.signup_to_paid_pct:.0f}% pay", va="center",
                fontsize=8.5, color=INK)
    ax.set_yticks(ys, d.channel.str.replace("_", " "))
    ax.set_xlim(0, d.signups.max() * 1.25)
    ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    ax.set_xlabel("Customer workspaces (first touch)")
    ax.legend(loc="lower right")
    li, me = d.set_index("channel").loc["linkedin_ads"], d.set_index("channel").loc["meta_ads"]
    frame(fig, ax, f"LinkedIn ads bring customers who pay ({li.paying_customers} of {li.signups}); "
          f"Meta brings sign-ups who don't ({me.paying_customers} of {me.signups})",
          "Signups and paying customers by the channel that first brought them. Internal workspaces excluded.",
          "marts.agg_marketing_channels (first touch)", grid_axis="x")
    return save(fig, "q6_channels.png")


def q6_cac(A) -> str:
    d = A["q6"]["channels"]
    d = d[d.spend_usd > 0]
    chans = ["linkedin_ads", "google_ads", "meta_ads"]
    fig, ax = new((9, 4.2))
    h = 0.34
    for i, (m, label) in enumerate([("first_touch", "first touch (used)"), ("last_touch", "last touch")]):
        vals = [float(d[(d.attribution_model == m) & (d.channel == c)].cac_usd.sum()) for c in chans]
        ys = np.arange(len(chans))[::-1] + (0.5 - i) * h
        ax.barh(ys, vals, height=h, color=SLOT[i], label=label, edgecolor=SURFACE, linewidth=1.5)
        for y, v in zip(ys, vals):
            ax.text(v + 80, y, money(v), va="center", fontsize=8.5, color=INK)
    ax.set_yticks(range(len(chans))[::-1], [c.replace("_", " ") for c in chans])
    ax.set_xlim(0, 10000)
    ax.xaxis.set_major_formatter(USD_K)
    ax.set_xlabel("Ad spend per paying customer (CAC), USD, Jun - Nov 2026")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, handlelength=1)
    ft = d[d.attribution_model == "first_touch"].set_index("channel").cac_usd
    frame(fig, ax, f"A paying customer costs ${ft['linkedin_ads'] / 1000:.1f}k via LinkedIn, "
          f"${ft['google_ads'] / 1000:.1f}k via Google, ${ft['meta_ads'] / 1000:.1f}k via Meta",
          "Spend (AED converted at the peg) / customers who paid at least one invoice. Last touch shown to show "
          "how much the model matters.",
          "marts.agg_marketing_channels", grid_axis="x")
    return save(fig, "q6_cac.png")


# --------------------------------------------------------------------------- Q7
def q7_movements(A) -> str:
    d = A["q7"]["movements"]
    d = d[d.month_label >= "2026-06"].fillna(0).reset_index(drop=True)
    fig, ax = new()
    x = np.arange(len(d))
    ax.bar(x, d.new_mrr_usd, width=0.55, color=SLOT[0], label="new", edgecolor=SURFACE, linewidth=2)
    ax.bar(x, d.expansion_mrr_usd, width=0.55, bottom=d.new_mrr_usd, color=BLUE_RAMP[0], label="expansion (upgrades)",
           edgecolor=SURFACE, linewidth=2)
    ax.bar(x, d.churned_mrr_usd, width=0.55, color=NEG, label="churned", edgecolor=SURFACE, linewidth=2)
    ax.axhline(0, color=INK, linewidth=1)
    for xi, r in d.iterrows():
        net = r.new_mrr_usd + r.expansion_mrr_usd + r.churned_mrr_usd
        top = r.new_mrr_usd + r.expansion_mrr_usd
        ax.text(xi, top + 120, f"net {'+' if net >= 0 else '-'}${abs(net):,.0f}", ha="center", fontsize=8.5, color=INK)
    ax.set_xticks(x, d.month_label)
    ax.yaxis.set_major_formatter(USD_K)
    ax.set_ylabel("MRR change in the month (USD)")
    ax.set_ylim(-5600, 5600)
    ax.legend(loc="lower left")
    nov = d.iloc[-1]
    frame(fig, ax, f"No customer cancelled until November; then {int(nov.churned_workspaces)} did, "
          f"taking ${-nov.churned_mrr_usd / 1000:.1f}k of MRR",
          "MRR movements by month: new customers, upgrades and cancellations. No contractions or reactivations "
          "occurred.",
          "marts.agg_mrr_movements")
    return save(fig, "q7_mrr_movements.png")


def q7_leaks(A) -> str:
    d = A["q7"]["leaks"].sort_values("amount_usd").reset_index(drop=True)
    names = {
        "unpaid_invoice_active_sub": "Failed invoices, customer still active",
        "unpaid_invoice_ended_sub": "Failed invoices, never recovered",
        "internal_usage_cost": "Provider cost of internal / test workspaces",
        "refunded_invoice": "Refunded subscription invoice",
        "free_plan_usage_cost": "Provider cost of free-plan usage",
        "credit_refunds": "Usage credits refunded by support",
        "usage_after_cancellation": "Usage after cancellation (access not revoked)",
        "overcharge_owed_to_customer": "Over-charged credits owed back (2026-11-03 bug)",
    }
    fig, ax = new()
    colors = [SLOT[0] if t.startswith("unpaid") else MUTED for t in d.leak_type]
    ax.barh(range(len(d)), d.amount_usd, height=0.6, color=colors, edgecolor=SURFACE, linewidth=2)
    for y, (v, w) in enumerate(zip(d.amount_usd, d.workspaces)):
        ax.text(v + 15, y, f"{money(v)}  ({w} workspace{'s' if w != 1 else ''})", va="center", fontsize=8.5, color=INK)
    ax.set_yticks(range(len(d)), [names[t] for t in d.leak_type])
    ax.set_xlim(0, d.amount_usd.max() * 1.4)
    ax.xaxis.set_major_formatter(USD)
    ax.set_xlabel("USD, Jun - Nov 2026 (usage-based items Sep - Nov)")
    top = d.iloc[-1]
    assert top.leak_type == "unpaid_invoice_active_sub"
    frame(fig, ax, f"Biggest leak: unpaid invoices. {int(top.workspaces)} customers still have access after failed "
          "payments",
          "Revenue we are owed but not collecting, or costs we carry with nothing in return. Churned MRR is shown "
          "separately in the MRR bridge.",
          "marts.fct_revenue_leaks", grid_axis="x")
    return save(fig, "q7_leaks.png")


CHARTS = [q1_queue_by_hour, q1_wait_distribution, q2_quota_eaters, q2_forecast, q3_margin_by_plan_field,
          q3_top_cost, q4_mrr, q4_weekly_runs, q5_overlap, q5_fill, q6_channels, q6_cac, q7_movements, q7_leaks]


def generate_all(results: dict | None = None) -> list[str]:
    A = results or analysis.run_all()
    paths = [chart(A) for chart in CHARTS]
    log.info("wrote %d charts to %s", len(paths), CHARTS_DIR)
    return paths


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    generate_all()
