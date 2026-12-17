-- Evidence for the guarded name + company rule (docs/DECISIONS.md D29), reproducible.
-- Grain: one row per comparison group. For pairs of records, how often do city and title
-- agree (where both records have them)?
--   1 known same person       records in the same strong cluster (shared email / LinkedIn),
--                             from different sources: what "the same person" looks like
--   2 name + company, passes  candidate pairs passing guards 1-3 (unique name + company, not
--     guards 1-3              two LinkedIn profiles, not two work emails), BEFORE the city guard
--   3 name + company, proven  candidate pairs with two LinkedIn profiles or two work emails at
--     different people        the company: what "different people, same name" looks like
-- If group 2 agrees like group 1 and unlike group 3, the rule links mostly real matches.
with records as (
    select r.*, c.strong_cluster_key
    from {{ ref('int_people__records') }} as r
    join {{ ref('int_people__strong_clusters') }} as c using (record_key)
),

candidate_pairs as (
    select
        case
            when k.unique_key and k.slug_ok and k.work_email_ok then '2 name + company, passes guards 1-3'
            when not k.slug_ok or not k.work_email_ok then '3 name + company, proven different people'
        end as comparison_group,
        a.city as city_a, b.city as city_b, a.title as title_a, b.title as title_b
    from {{ ref('int_people__name_company_candidates') }} as k
    join records as a
        on a.strong_cluster_key = k.cluster_a and a.name_key = k.name_key and a.company_key = k.company_key
    join records as b
        on b.strong_cluster_key = k.cluster_b and b.name_key = k.name_key and b.company_key = k.company_key
),

true_pairs as (
    select '1 known same person (shared email / LinkedIn)' as comparison_group,
           a.city as city_a, b.city as city_b, a.title as title_a, b.title as title_b
    from records as a
    join records as b
        on b.strong_cluster_key = a.strong_cluster_key and b.source > a.source
),

all_pairs as (
    select * from true_pairs
    union all
    select * from candidate_pairs where comparison_group is not null
)

select
    comparison_group,
    count(*) as record_pairs,
    round(100.0 * avg((city_a = city_b)::int) filter (where city_a is not null and city_b is not null), 1) as city_agree_pct,
    round(100.0 * avg((title_a = title_b)::int) filter (where title_a is not null and title_b is not null), 1) as title_agree_pct
from all_pairs
group by comparison_group
order by comparison_group
