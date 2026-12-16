-- The channel rule trusts the campaign first. That is only safe if, whenever a signup
-- has both a campaign and a source, they point at the same channel.
select a.workspace_id, 'first' as touch, a.first_utm_campaign as campaign, a.first_utm_source as source
from {{ ref('stg_signup_attribution') }} as a
join {{ ref('utm_campaigns') }} as c on c.campaign = a.first_utm_campaign
join {{ ref('utm_sources') }} as s on s.utm_source = a.first_utm_source
where c.channel <> s.channel
union all
select a.workspace_id, 'last', a.last_utm_campaign, a.last_utm_source
from {{ ref('stg_signup_attribution') }} as a
join {{ ref('utm_campaigns') }} as c on c.campaign = a.last_utm_campaign
join {{ ref('utm_sources') }} as s on s.utm_source = a.last_utm_source
where c.channel <> s.channel
