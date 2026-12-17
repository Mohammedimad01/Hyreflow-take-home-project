-- Grain: one row per people source and field. Which source should we trust for what (Q5)?
--   fill_pct           share of the source's records that have the field
--   people_covered     unique people for whom this source supplies the field
--   compared_pairs /   for people found in 2+ sources: pairs of this source's record and
--   agree_pct          another source's record where both have the field, and how often the
--                      values are equal. A source that disagrees with the others is either
--                      stale or wrong.
--   newer_when_differs share of disagreeing pairs where this source's record is the more
--                      recently observed one: when it disagrees, is it because it is fresher?
with r as (
    select c.person_id, p.*
    from {{ ref('int_people__records') }} as p
    join {{ ref('int_people__clusters') }} as c using (record_key)
),

emails as (
    select record_key, min(id_value) filter (where not is_personal_email) as work_email
    from {{ ref('int_people__identifiers') }}
    where id_type = 'email'
    group by 1
),

long as (
    select r.person_id, r.source, r.record_key, r.observed_at, f.field, f.value
    from r
    left join emails as e using (record_key)
    cross join lateral (values
        ('work_email', e.work_email),
        ('linkedin', r.linkedin_slug),
        ('phone', r.phone),
        ('title', r.title),
        ('company', r.company),
        ('city', r.city)
    ) as f (field, value)
),

pairs as (
    select a.source, a.field,
           count(*) as compared_pairs,
           count(*) filter (where a.value = b.value) as agreeing_pairs,
           count(*) filter (where a.value <> b.value) as differing_pairs,
           count(*) filter (where a.value <> b.value and a.observed_at > b.observed_at) as newer_when_differs
    from long as a
    join long as b
        on b.person_id = a.person_id and b.field = a.field and b.source <> a.source
    where a.value is not null and b.value is not null
    group by 1, 2
)

select
    l.source,
    l.field,
    count(*) as records,
    count(l.value) as records_with_field,
    round(100.0 * count(l.value) / count(*), 1) as fill_pct,
    count(distinct l.person_id) filter (where l.value is not null) as people_covered,
    coalesce(p.compared_pairs, 0) as compared_pairs,
    round(100.0 * p.agreeing_pairs / nullif(p.compared_pairs, 0), 1) as agree_pct,
    round(100.0 * p.newer_when_differs / nullif(p.differing_pairs, 0), 1) as newer_when_differs_pct,
    percentile_disc(0.5) within group (order by l.observed_at)::date as median_observed_date
from long as l
left join pairs as p using (source, field)
group by l.source, l.field, p.compared_pairs, p.agreeing_pairs, p.differing_pairs, p.newer_when_differs
