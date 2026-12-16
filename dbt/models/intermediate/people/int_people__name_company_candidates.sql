-- Grain: one row per pair of strong clusters that share a name + company, with the verdict
-- of every guard. int_people__name_company_links keeps only the pairs that pass them all.
-- Keeping the rejected pairs makes the fallback auditable: for each one you can see which
-- guard stopped it.
--
-- Why a fallback exists: the CRM has no LinkedIn and scraped profiles have no email, so a
-- CRM contact and a scraped profile of the same person can never share a strong identifier.
--
-- Why it is guarded: name + company is NOT unique. 93 name+company keys hold two different
-- LinkedIn slugs (e.g. two Aisha Fischers at Cedarline), and the CRM has ahmed.koch@ and
-- ahmed.koch2@ at the same company. A pair is linked only if ALL hold:
--   1. unique_key:   exactly two clusters carry this name + company. With three or more we
--                    cannot tell which two are the same person, so we link none.
--   2. slug_ok:      not both have a LinkedIn slug. Equal slugs would already have merged
--                    them, so two slugs = two profiles = two people.
--   3. work_email_ok: not both have a work email at that company's domain (same reasoning:
--                    two addresses at one company = two people).
--   4. city_ok:      their cities do not contradict. Records of the same person agree on city
--                    100% of the time in this data.
-- Evidence: pairs passing 1-3 agree on city 95.9% / title 80.0%, like known true matches
-- (100% / 78.5%) and unlike pairs proven different (15.6% / 8.6%). docs/DECISIONS.md D29.
with
records as (
    select r.*, c.strong_cluster_key
    from {{ ref('int_people__records') }} as r
    join {{ ref('int_people__strong_clusters') }} as c using (record_key)
),

cluster_facts as (
    select
        strong_cluster_key,
        count(linkedin_slug) > 0 as has_slug,
        array_agg(distinct city order by city) filter (where city is not null) as cities
    from records
    group by strong_cluster_key
),

cluster_work_domains as (
    select distinct c.strong_cluster_key, split_part(i.id_value, '@', 2) as email_domain
    from {{ ref('int_people__identifiers') }} as i
    join {{ ref('int_people__strong_clusters') }} as c using (record_key)
    where i.id_type = 'email' and not i.is_personal_email
),

keys as (
    select distinct name_key, company_key, strong_cluster_key
    from records
    where company_key is not null
),

key_size as (
    select name_key, company_key, count(*) as clusters_sharing_key
    from keys
    group by 1, 2
    having count(*) >= 2
),

pairs as (
    select a.name_key, a.company_key, s.clusters_sharing_key,
           a.strong_cluster_key as cluster_a, b.strong_cluster_key as cluster_b
    from keys as a
    join keys as b
        on b.name_key = a.name_key and b.company_key = a.company_key
        and b.strong_cluster_key > a.strong_cluster_key
    join key_size as s on s.name_key = a.name_key and s.company_key = a.company_key
),

judged as (
    select
        p.*,
        p.clusters_sharing_key = 2 as unique_key,
        not (fa.has_slug and fb.has_slug) as slug_ok,
        not exists (
            select 1
            from cluster_work_domains as da
            join cluster_work_domains as db on db.email_domain = da.email_domain
            where da.strong_cluster_key = p.cluster_a
              and db.strong_cluster_key = p.cluster_b
              and split_part(da.email_domain, '.', 1) = p.company_key
        ) as work_email_ok,
        (fa.cities is null or fb.cities is null or fa.cities && fb.cities) as city_ok,
        fa.cities as cities_a,
        fb.cities as cities_b
    from pairs as p
    join cluster_facts as fa on fa.strong_cluster_key = p.cluster_a
    join cluster_facts as fb on fb.strong_cluster_key = p.cluster_b
)

select
    *,
    {{ 'true' if var('people_name_company_fallback') else 'false' }}
        and unique_key and slug_ok and work_email_ok and city_ok as is_linked,
    case
        when not unique_key then 'blocked: 3+ people share this name + company'
        when not slug_ok then 'blocked: two different LinkedIn profiles'
        when not work_email_ok then 'blocked: two different work emails at the company'
        when not city_ok then 'blocked: cities contradict'
        when not {{ 'true' if var('people_name_company_fallback') else 'false' }} then 'fallback switched off'
        else 'linked'
    end as verdict
from judged
