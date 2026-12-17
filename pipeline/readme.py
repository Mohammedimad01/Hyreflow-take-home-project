"""Fill the generated blocks of README.md from the database.

README.md is written by hand, but every block that contains numbers sits between
    <!-- BEGIN GENERATED: name -->  ...  <!-- END GENERATED: name -->
markers and is rewritten here on every rebuild, from the same queries as docs/ANSWERS.md.
The hand-written prose outside the markers carries no data numbers, so every number in
the README traces back to a query. `make verify` proves it: after a rebuild from raw/,
README.md is unchanged.
"""
from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

import psycopg

from pipeline import analysis, answers
from pipeline.config import ROOT, conninfo

log = logging.getLogger(__name__)
README = ROOT / "README.md"
MARK = re.compile(r"(<!-- BEGIN GENERATED: (\w+) -->\n)(.*?)(<!-- END GENERATED: \2 -->)", re.S)

# Short wording for the problems table. Counts and fix locations come from audit.audit_data_problems.
PROBLEMS = {
    "P01": ("`byok` written many ways (0/1, true/false, yes/no, any case)", "mapped to a boolean"),
    "P02": ("`byok` blank", "inferred from the workspace's provider calls (all on our keys -> false); tested for every workspace"),
    "P03": ("'current plan' and plan history never updated on cancellation", "plan on any date taken from subscriptions"),
    "P04": ("internal / test workspaces mixed in with customers", "explicit seed list -> `is_internal`; out of customer metrics, kept in quota usage"),
    "P05": ("plan-history timestamps in two formats, one with no zone", "both parsed; zone-less read as UTC (DATA.md)"),
    "P06": ("run status spelled many ways (success, SUCCEEDED, error, canceled ...)", "lower-cased and mapped"),
    "P07": ("runs that never finished: worker dead, never re-queued", "status `stalled`; out of durations, counted as failures"),
    "P08": ("run started a few seconds before it was created (clock skew)", "queue time clamped at 0"),
    "P09": ("re-queued runs: `started_at` is the last attempt", "flagged and reported separately; wait = queue + processing"),
    "P10": ("free repeats (15-minute cache) not flagged", "rule rebuilt in recursive SQL; matches the zero-call runs exactly"),
    "P11": ("request filters use aliases (LDN / London ...)", "not fixed: no answer uses them"),
    "P12": ("provider calls in two JSON schemas (switch on 2026-10-20)", "both mapped onto one set of columns"),
    "P13": ("provider names upper case in older files", "lower-cased"),
    "P14": ("call cost in cents in newer files", "divided by 100"),
    "P15": ("duplicate call lines", "deduplicated on `call_id` (copies proven identical; ledger agrees)"),
    "P16": ("call outcome null on errors (new schema)", "set to `error`"),
    "P17": ("call timestamps run past the run's finish", "calls run in parallel, so call timestamps can't time a run: durations come from runs (cross-check in Q1)"),
    "P18": ("credits reserved and never charged or released", "flagged as open reservations, never revenue"),
    "P19": ("ledger over-charges, all on 2026-11-03", "billable credits capped at what the calls earned; amount owed back tracked"),
    "P20": ("refunds booked days after the charge", "net credits = charged - refunded"),
    "P21": ("product-event times in local offsets", "converted to UTC (tested: events then line up with their runs)"),
    "P22": ("product-event tracking is lossy", "not fixed: activity comes from runs (documented)"),
    "P23": ("duplicate invoices (void re-issues)", "void invoices excluded; one invoice per period tested"),
    "P24": ("failed invoices, some on active subscriptions", "flagged; reported as unpaid MRR"),
    "P25": ("refunded invoice", "not counted as cash collected"),
    "P26": ("annual plans billed once upfront", "MRR = price / 12; revenue spread by day"),
    "P27": ("UTM source variants (adwords, Google, lnkd, fb ...)", "mapped to channels (seed)"),
    "P28": ("UTM medium variants that contradict the platform", "normalised; not used to pick the channel"),
    "P29": ("UTM campaign case / hyphen variants", "lower-cased, `-` -> `_`"),
    "P30": ("signups with no UTM", "referrer -> organic search / referral, else direct"),
    "P31": ("LinkedIn ad spend in AED (Jun - Sep)", "converted at the fixed 3.6725 peg (seed)"),
    "P32": ("internal workspaces appear as signups", "excluded via `is_internal`"),
    "P33": ("vendor records with several emails", "one row per email; every email is a match key"),
    "P34": ("duplicate people inside the vendor file", "merged by shared email / LinkedIn"),
    "P35": ("LinkedIn URLs in several shapes, some upper case", "normalised to one lower-case slug"),
    "P36": ("vendor records missing LinkedIn / location", "filled from other sources by survivorship"),
    "P37": ("CRM emails upper case / trailing spaces", "trimmed and lower-cased"),
    "P38": ("CRM phone placeholders (n/a, null, -)", "set to null"),
    "P39": ("CRM phones in several formats", "normalised to E.164 (+1...); a test proves none is lost"),
    "P40": ("CRM placeholders in city / title / company", "set to null"),
    "P41": ("CRM names typed 'LAST, First'", "split and re-cased"),
    "P42": ("city variants (Munchen, Bengaluru, ' Area', ', UK' ...)", "mapped to a canonical city (seed)"),
    "P43": ("scraped headline mixes title and company", "parsed into both"),
    "P44": ("job-title abbreviations (PM, EM, AE ...)", "expanded (seed)"),
    "P45": ("duplicate contacts inside the CRM", "merged by shared email"),
    "P46": ("different people share name and company", "name is never a primary match key; guarded fallback only"),
}


def n(v) -> str:
    return f"{int(v):,}"


def problems_block(conn) -> str:
    with conn.cursor() as cur:
        cur.execute("select problem_id, rows_affected, detail, fixed_in from audit.audit_data_problems order by problem_id")
        rows = cur.fetchall()
    missing = {r[0] for r in rows} ^ set(PROBLEMS)
    assert not missing, f"problems table and audit model disagree: {missing}"
    out = ["| # | problem | rows affected | fix | where the fix lives |", "|---|---|---|---|---|"]
    for pid, rows_affected, detail, fixed_in in rows:
        problem, fix = PROBLEMS[pid]
        count = n(rows_affected) + (f" ({detail})" if detail else "")
        where = re.sub(r"(dbt/[\w/.]+|pipeline/[\w/.]+)", r"`\1`", fixed_in)
        out.append(f"| {pid} | {problem} | {count} | {fix} | {where} |")
    return "\n".join(out)


def people_block(conn) -> str:
    with conn.cursor() as cur:
        cur.execute("""
            select (select count(*) from marts.person_source_map),
                   (select count(*) from marts.dim_people),
                   (select count(distinct strong_cluster_key) from intermediate.int_people__strong_clusters),
                   (select count(*) from intermediate.int_people__name_company_links),
                   (select count(*) from intermediate.int_people__name_company_candidates where not is_linked)""")
        records, people, strong, links, blocked = cur.fetchone()
        cur.execute("""
            select source, count(*), count(distinct person_id) from marts.person_source_map group by 1 order by 1""")
        per_source = cur.fetchall()
        cur.execute("select comparison_group, record_pairs, city_agree_pct, title_agree_pct "
                    "from audit.audit_name_company_evidence order by 1")
        evidence = cur.fetchall()
    lines = [f"**{n(records)} source records -> {n(people)} unique people.** Email and LinkedIn matching alone gives "
             f"{n(strong)}; the guarded name + company rule adds {n(links)} links and blocks {n(blocked)} risky candidates.",
             "", "| source | records | unique people in it |", "|---|---|---|"]
    lines += [f"| {s} | {n(r)} | {n(p)} |" for s, r, p in per_source]
    lines += ["", "Evidence that the name + company links are real matches (record pairs where both values are known):",
              "", "| comparison group | record pairs | city agrees | title agrees |", "|---|---|---|---|"]
    lines += [f"| {g[2:]} | {n(c)} | {ca}% | {ta}% |" for g, c, ca, ta in evidence]
    return "\n".join(lines)


def tests_block() -> str:
    path = Path(os.environ.get("DBT_TARGET_PATH", ROOT / "dbt" / "target")) / "run_results.json"
    results = json.loads(path.read_text())["results"]
    kinds: dict[str, int] = {}
    for r in results:
        kind = r["unique_id"].split(".")[0]
        kinds[kind] = kinds.get(kind, 0) + 1
    bad = [r["unique_id"] for r in results if r["status"] not in ("success", "pass")]
    assert not bad, f"dbt results not all passing: {bad[:5]}"
    return (f"`dbt build` on the last rebuild: **{kinds.get('model', 0)} models, {kinds.get('seed', 0)} seeds and "
            f"{kinds.get('test', 0)} tests, all passing.**")


def render(results: dict | None = None) -> str:
    A = results or analysis.run_all()
    with psycopg.connect(conninfo()) as conn:
        blocks = {
            "tldr": "\n".join(f"- {h}" for h in answers.headlines(A)),
            "problems": problems_block(conn),
            "people": people_block(conn),
            # demote the answer headings one level so they sit under "## The seven answers"
            "answers": re.sub(r"^## ", "### ", answers.sections(A, chart_dir="docs/charts"), flags=re.M),
            "tests": tests_block(),
        }
    text = README.read_text(encoding="utf-8")
    found = {m.group(2) for m in MARK.finditer(text)}
    assert found == set(blocks), f"README markers {sorted(found)} != generated blocks {sorted(blocks)}"
    text = MARK.sub(lambda m: m.group(1) + blocks[m.group(2)].strip() + "\n" + m.group(4), text)
    README.write_text(text, encoding="utf-8")
    log.info("README.md generated blocks refreshed: %s", ", ".join(sorted(blocks)))
    return str(README)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    render()
