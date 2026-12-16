-- P15: deduplicating provider calls on call_id is only safe if every copy of a call
-- is identical. Fails for any call_id whose copies differ in content.
select
    coalesce(line::jsonb ->> 'call_id', line::jsonb ->> 'id') as call_id,
    count(*) as copies,
    count(distinct line::jsonb) as distinct_versions
from {{ source('raw', 'provider_calls') }}
group by 1
having count(distinct line::jsonb) > 1
