-- No person may combine records that are clearly different people:
--   * two different LinkedIn slugs            (a slug identifies one profile)
--   * two different names                     (after case / accent folding)
--   * two different work emails at one domain (firstname.lastname@ vs firstname.lastname2@)
--   * two different cities                    (all records of one person agree on city)
with r as (
    select c.person_id, p.*
    from {{ ref('int_people__clusters') }} as c
    join {{ ref('int_people__records') }} as p using (record_key)
),

work_emails as (
    select c.person_id, split_part(i.id_value, '@', 2) as domain, count(distinct i.id_value) as n
    from {{ ref('int_people__identifiers') }} as i
    join {{ ref('int_people__clusters') }} as c using (record_key)
    where i.id_type = 'email' and not i.is_personal_email
    group by 1, 2
)

select person_id, 'linkedin slugs' as conflict, count(distinct linkedin_slug) as distinct_values
from r group by person_id having count(distinct linkedin_slug) > 1
union all
select person_id, 'names', count(distinct name_key) from r group by person_id having count(distinct name_key) > 1
union all
select person_id, 'cities', count(distinct city) from r group by person_id having count(distinct city) > 1
union all
select person_id, 'work emails at ' || domain, n from work_emails where n > 1
