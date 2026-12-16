-- Grain: one row per source record, with the strong cluster it belongs to.
--
-- Records sharing an email or a LinkedIn slug are the same person, and the relation is
-- transitive (A shares an email with B, B shares a slug with C => A, B, C are one person).
-- That is "connected components" on a graph whose nodes are records and whose edges are
-- shared identifiers.
--
-- Implemented as a recursive transitive closure: start from every edge (both directions,
-- plus each node to itself) and keep following edges until no new (node, reachable) pair
-- appears. UNION (not UNION ALL) discards pairs already found, so it always terminates.
-- A node's cluster is the smallest record_key it can reach: deterministic and independent
-- of row order. Clusters here are tiny (at most 4 records) so the closure is cheap.
with recursive
edges as (
    -- star edges: every record holding an identifier -> the smallest record holding it
    select i.record_key as a, min(i.record_key) over (partition by i.id_type, i.id_value) as b
    from {{ ref('int_people__identifiers') }} as i
),

undirected as (
    select a, b from edges
    union
    select b, a from edges
    union
    select record_key, record_key from {{ ref('int_people__records') }}
),

reach (node, reachable) as (
    select a, b from undirected
    union
    select r.node, u.b
    from reach as r
    join undirected as u on u.a = r.reachable
)

select node as record_key, min(reachable) as strong_cluster_key
from reach
group by node
