"""Write docs/PEOPLE_MERGE.md: people-merge statistics and 10 tricky examples.

Every number and example is queried from the database built by dbt. Examples are
selected by a rule with an explicit ORDER BY (never a hand-picked id), so the report
is regenerated identically on every rebuild.
"""
from __future__ import annotations

import logging

import psycopg

from pipeline.config import ROOT, conninfo

log = logging.getLogger(__name__)
OUT = ROOT / "docs" / "PEOPLE_MERGE.md"

RECORDS_SQL = """
select r.source, r.record_id, r.full_name, string_agg(i.id_value, ', ' order by i.id_value) filter (where i.id_type = 'email') as emails,
       r.linkedin_slug, r.title, r.company, r.city, to_char(r.observed_at, 'YYYY-MM-DD') as observed, c.person_id
from intermediate.int_people__records r
join intermediate.int_people__clusters c using (record_key)
left join intermediate.int_people__identifiers i using (record_key)
where {where}
group by r.source, r.record_id, r.full_name, r.linkedin_slug, r.title, r.company, r.city, r.observed_at, c.person_id
order by c.person_id, r.source, r.record_id
"""

PERSON_SQL = """
select person_id, full_name, primary_email, personal_email, linkedin_slug, title, company, city, phone, source_records
from marts.dim_people where person_id = any(%s) order by person_id
"""

# (title, why it is tricky, SQL returning the person_ids or record filter to show, explanation of the outcome)
EXAMPLES = [
    (
        "CRM and scraped joined through two vendor records (transitive match)",
        "The CRM has no LinkedIn and scraped profiles have no email, so these two records share nothing. "
        "They are joined because vendor records carry both identifiers, and two vendor records of the same "
        "person bridge them: A–B and B–C means A, B, C are one person.",
        """select person_id from marts.dim_people
           where source_records = 4 and in_crm and in_scraped and vendor_records = 2 and not linked_by_name_company
           order by person_id limit 1""",
        "One person from four records, joined by email and LinkedIn only (no name matching involved).",
    ),
    (
        "Duplicate records inside the vendor file",
        "The vendor sold us the same person twice (same email / LinkedIn).",
        """select person_id from marts.dim_people
           where vendor_records = 2 and source_records = 2 order by person_id limit 1""",
        "Both vendor records map to one person_id.",
    ),
    (
        "Job change: sources disagree on the company",
        "Same LinkedIn slug, different employer. Each record's work email matches its own company, so this "
        "is a job move, not a typo.",
        """select c.person_id
           from intermediate.int_people__clusters c join intermediate.int_people__records r using (record_key)
           group by c.person_id
           having count(distinct r.company_key) > 1 and max(r.observed_at) - min(r.observed_at) > interval '60 days'
           order by c.person_id limit 1""",
        "Title and company come together from the most recently observed record. A work address at a former "
        "employer will bounce, so the primary email is a work address at the current company if known, otherwise "
        "the personal one.",
    ),
    (
        "Upper-case, scheme-less LinkedIn URL",
        "Vendor writes `linkedin.com/in/NAME-ZZ…` in capitals with no scheme; the scraped profile has "
        "`https://www.linkedin.com/in/name-zz…`. Compared as text they differ.",
        """select c.person_id from staging.stg_vendor_people v
           join staging.stg_scraped_profiles s using (linkedin_slug)
           join intermediate.int_people__clusters c on c.record_key = 'vendor:' || v.vendor_id
           where v.linkedin_url ~ '/in/[^/?]*[A-Z]' order by v.vendor_id limit 1""",
        "Both normalise to the same lower-case slug and merge.",
    ),
    (
        "CRM name typed as 'LAST, First'",
        "First name empty and `last_name` = 'SURNAME, First' (problem P41).",
        """select c.person_id from raw.crm_contacts r
           join intermediate.int_people__clusters c on c.record_key = 'crm:' || r.id
           join marts.dim_people d using (person_id)
           where r.first_name = '' and d.in_vendor and not d.linked_by_name_company order by r.id limit 1""",
        "The name is split and re-cased in staging, and the record still merges on its email.",
    ),
    (
        "Name + company fallback: a CRM contact and a scraped profile with no shared identifier",
        "Nothing strong links them. Exactly two clusters in all data carry this name at this company, they do "
        "not have two different LinkedIn profiles or two work emails there, and their cities agree.",
        """select c.person_id from intermediate.int_people__name_company_candidates k
           join intermediate.int_people__clusters c on c.record_key = k.cluster_a
           join marts.dim_people d using (person_id)
           where k.is_linked and k.cluster_a like 'crm:%%' and k.cluster_b like 'scraped:%%' and d.source_records = 2
           order by k.cluster_a limit 1""",
        "Linked (guarded fallback, rule D29). Every CRM + scraped person in the overlap table exists only because of this rule.",
    ),
    (
        "Same name, same company, different people",
        "Three clusters are 'Aisha Fischer' at Cedarline: two have different LinkedIn profiles and different "
        "work emails (aisha.fischer@ vs aisha.fischer2@), the third only a personal gmail.",
        """select person_id from marts.dim_people where full_name = 'Aisha Fischer' and company = 'Cedarline'
           order by person_id""",
        "Kept as three people. The gmail-only record is probably one of the other two (same city as one), but "
        "with three candidates sharing the name we refuse to guess.",
    ),
    (
        "Two work emails at one company: firstname.lastname@ and firstname.lastname2@",
        "The company issued a numbered address to a second person with the same name.",
        """select c.person_id from intermediate.int_people__name_company_candidates k
           join intermediate.int_people__clusters c on c.record_key in (k.cluster_a, k.cluster_b)
           where k.verdict = 'blocked: two different work emails at the company'
             and k.name_key = (select min(name_key) from intermediate.int_people__name_company_candidates
                               where verdict = 'blocked: two different work emails at the company')
           group by c.person_id order by c.person_id""",
        "Fallback blocked by the work-email guard: two people.",
    ),
    (
        "Name + company match blocked because the cities contradict",
        "Exactly two clusters share the name and company and nothing else rules them out, but one is in one "
        "city and the other elsewhere. All records of a person agree on city in this data.",
        """select c.person_id from intermediate.int_people__name_company_candidates k
           join intermediate.int_people__clusters c on c.record_key in (k.cluster_a, k.cluster_b)
           where k.verdict = 'blocked: cities contradict'
             and k.cluster_a = (select min(cluster_a) from intermediate.int_people__name_company_candidates
                                where verdict = 'blocked: cities contradict')
           group by c.person_id order by c.person_id""",
        "Kept apart (see the verdict table above for how many pairs this guard blocked).",
    ),
    (
        "Two CRM contacts of one person: work email and personal email",
        "A recruiter created the contact twice, once with a work address and once with a gmail. No shared "
        "email, no LinkedIn in the CRM.",
        """select person_id from marts.dim_people
           where crm_records = 2 and source_records = 2 and linked_by_name_company order by person_id limit 1""",
        "Linked by the guarded fallback; the work email becomes the primary email, the gmail the personal one.",
    ),
]


def md_table(cols: list[str], rows: list[tuple]) -> str:
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        out.append("| " + " | ".join("" if v is None else str(v).replace("|", "\\|") for v in r) + " |")
    return "\n".join(out)


def query(cur: psycopg.Cursor, sql: str, params=None) -> tuple[list[str], list[tuple]]:
    cur.execute(sql, params)
    return [d.name for d in cur.description], cur.fetchall()


def build() -> str:
    lines = ["# People merge", "",
             "Generated by `pipeline/people_report.py` from the database after every rebuild. Do not edit by hand.",
             "Method and rules: `docs/DECISIONS.md` (D29–D31) and the SQL in `dbt/models/intermediate/people/`.", ""]
    with psycopg.connect(conninfo()) as conn, conn.cursor() as cur:
        cols, rows = query(cur, """
            select source, count(*) as records, count(distinct person_id) as people
            from marts.person_source_map group by source
            union all select 'all sources', count(*), count(distinct person_id) from marts.person_source_map
            order by records""")
        lines += ["## Result", "", md_table(cols, rows), ""]
        cols, rows = query(cur, """
            select (select count(distinct strong_cluster_key) from intermediate.int_people__strong_clusters) as people_from_email_and_linkedin_only,
                   (select count(*) from intermediate.int_people__name_company_links) as name_company_links_added,
                   (select count(*) from marts.dim_people) as unique_people""")
        lines += [md_table(cols, rows), ""]
        cols, rows = query(cur, """
            select concat_ws(' + ', case when in_vendor then 'vendor' end, case when in_crm then 'crm' end,
                             case when in_scraped then 'scraped' end) as found_in,
                   count(*) as people, count(*) filter (where linked_by_name_company) as of_which_needed_name_company
            from marts.dim_people group by 1 order by 2 desc, 1""")
        lines += ["### Overlap: where each person is found", "", md_table(cols, rows), ""]
        cols, rows = query(cur, """
            select source_records as records_per_person, count(*) as people from marts.dim_people group by 1 order by 1""")
        lines += ["### Records per person", "", md_table(cols, rows), ""]
        cols, rows = query(cur, """
            select verdict, count(*) as candidate_pairs from intermediate.int_people__name_company_candidates
            group by 1 order by 2 desc, 1""")
        lines += ["### Name + company fallback: every candidate pair and its verdict", "",
                  "Pairs of strong clusters sharing a name and company. Only `linked` pairs are merged.", "",
                  md_table(cols, rows), ""]
        cols, rows = query(cur, "select * from audit.audit_name_company_evidence order by comparison_group")
        lines += ["### Evidence that the guarded fallback links real matches", "",
                  "Record pairs and how often their city and title agree (where both are known). Pairs that pass "
                  "the guards behave like known matches, not like people who merely share a name.", "",
                  md_table(cols, rows), ""]

        lines += ["## 10 tricky examples", ""]
        for n, (title, why, select_sql, outcome) in enumerate(EXAMPLES, start=1):
            cur.execute(select_sql)
            ids = [r[0] for r in cur.fetchall()]
            if not ids:
                raise RuntimeError(f"example {n} ({title}) selected nothing")
            rcols, rrows = query(cur, RECORDS_SQL.format(where="c.person_id = any(%s)"), (ids,))
            pcols, prows = query(cur, PERSON_SQL, (ids,))
            lines += [f"### {n}. {title}", "", f"**Why it is tricky:** {why}", "",
                      "Source records:", "", md_table(rcols, rrows), "",
                      f"**Result:** {outcome}", "", md_table(pcols, prows), ""]
    return "\n".join(lines)


def write() -> str:
    OUT.write_text(build(), encoding="utf-8")
    log.info("wrote %s", OUT)
    return str(OUT)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    write()
