-- Grain: one row per source record, with its final person cluster and person_id.
--
-- Final clusters = connected components over strong clusters joined by the name + company
-- links (same recursive closure as int_people__strong_clusters, one level up).
--
-- person_id is derived from the cluster's members, never from row order or randomness:
-- 'p_' + the first 16 hex chars of md5(smallest record_key in the cluster). It is stable
-- across rebuilds and only changes if the person's membership changes such that a record
-- with a smaller key joins (documented trade-off, D30).
with recursive
links as (
    select cluster_a as a, cluster_b as b from {{ ref('int_people__name_company_links') }}
    union
    select cluster_b, cluster_a from {{ ref('int_people__name_company_links') }}
    union
    select distinct strong_cluster_key, strong_cluster_key from {{ ref('int_people__strong_clusters') }}
),

reach (node, reachable) as (
    select a, b from links
    union
    select r.node, l.b from reach as r join links as l on l.a = r.reachable
),

final_cluster as (
    select node as strong_cluster_key, min(reachable) as cluster_key
    from reach
    group by node
),

membership as (
    select
        s.record_key,
        s.strong_cluster_key,
        f.cluster_key,
        min(s.record_key) over (partition by f.cluster_key) as anchor_record_key
    from {{ ref('int_people__strong_clusters') }} as s
    join final_cluster as f using (strong_cluster_key)
)

select
    m.record_key,
    r.source,
    r.record_id,
    'p_' || left(md5(m.anchor_record_key), 16) as person_id,
    m.strong_cluster_key,
    -- how this record came to belong to the person
    case
        when m.strong_cluster_key <> m.cluster_key
          or exists (select 1 from {{ ref('int_people__name_company_links') }} l
                     where m.strong_cluster_key in (l.cluster_a, l.cluster_b))
            then 'strong id + name/company link'
        when count(*) over (partition by m.strong_cluster_key) > 1 then 'strong id (email / linkedin)'
        else 'single record'
    end as match_basis
from membership as m
join {{ ref('int_people__records') }} as r using (record_key)
