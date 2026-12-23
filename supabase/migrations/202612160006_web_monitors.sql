begin;
alter table aedrova_private.bud_missions
 drop constraint bud_missions_hours_check,
 drop constraint bud_missions_source_check,
 add constraint bud_missions_source_check check(source in
 ('Hacker News','GitHub','Cross-source','Research papers','Open source','Public page','Startup opportunities','Web discovery')),
 add column page_state jsonb not null default '{}',
 add column last_checked timestamptz,
 add column checks bigint not null default 0,
 add column checked int,
 add column unavailable int,
 add column elapsed_ms int;
alter table aedrova_private.bud_missions rename column hours to minutes;
update aedrova_private.bud_missions set minutes=minutes*60;
alter table aedrova_private.bud_missions add constraint monitor_frequency
 check(minutes in (5,15,60,360,1440,10080));


create or replace function public.personal_work(p_workspace uuid,p_bud uuid,p_action text,p_data jsonb default '{}')
returns jsonb language plpgsql security definer set search_path='' as $$
declare actor uuid:=aedrova_private.require_user(); msg aedrova_private.bud_mail;
 target uuid:=(p_data->>'p_id')::uuid; reply uuid:=(p_data->>'p_reply_to')::uuid;
 content text:=p_data->>'p_body';
 cadence int; recipient uuid; mission aedrova_private.bud_missions;
begin
 perform 1 from aedrova_private.personal_buds b join public.workspace_members m using(workspace_id,user_id)
 where b.workspace_id=p_workspace and b.user_id=actor and b.id=p_bud
 and m.role in ('owner','admin','member') for update of b;
 if not found then raise exception 'Personal Bud unavailable' using errcode='42501'; end if;
 if p_action in ('create','reschedule','specialize','run','resume','accept') and not exists(
    select from aedrova_private.personal_buds where id=p_bud and (settings->'capabilities')?'research'
 ) then raise exception 'Enable Research in your Bud settings' using errcode='42501'; end if;
 if p_action in ('create','reschedule') then
  cadence:=coalesce((p_data->>'minutes')::int,60*(p_data->>'hours')::int);
 end if;
 if p_action='reschedule' then
  update aedrova_private.bud_missions set minutes=cadence,
   due=case when lease is not null or failures>0 then due
    else greatest(now(),last_started+make_interval(mins=>cadence)) end
   where id=target and bud_id=p_bud and workspace=p_workspace;
  if not found then raise exception 'Mission unavailable' using errcode='42501'; end if;
 elsif p_action='specialize' then
  update aedrova_private.bud_missions set specialist=p_data->>'specialist',lease=null
   where id=target and bud_id=p_bud and workspace=p_workspace;
  if not found then raise exception 'Mission unavailable' using errcode='42501'; end if;
 elsif p_action='history' then
  return (select coalesce(jsonb_agg(x order by created_at,id),'[]') from (
   select * from aedrova_private.bud_mail where bud_id=p_bud order by created_at desc,id desc limit 100
  ) x);
 elsif p_action='append' then
  select * into msg from aedrova_private.bud_mail where id=target;
  if found then
   if msg.bud_id<>p_bud or msg.body is distinct from content or msg.reply_to is distinct from reply
    then raise exception 'Message conflict'; end if;
   return to_jsonb(msg);
  end if;
  if reply is not null and not exists(select from aedrova_private.bud_mail
   where id=reply and bud_id=p_bud and role='user') then raise exception 'Invalid reply'; end if;
  if (select count(*) from aedrova_private.bud_mail where bud_id=p_bud
   and created_at>now()-interval '1 minute')>=30 then raise exception 'Try again in a minute'; end if;
  insert into aedrova_private.bud_mail(id,bud_id,role,body,reply_to,specialist)
   values(target,p_bud,case when reply is null then 'user' else 'assistant' end,content,reply,p_data->>'specialist')
   returning * into msg;
  return to_jsonb(msg);
 elsif p_action='create' then
  if p_data->>'source'='Public page' and content !~ '^https://([A-Za-z0-9-]+[.])+[A-Za-z]{2,63}(/[a-zA-Z0-9._~/%+-]*)?$'
   then raise exception 'Use a public HTTPS page'; end if;
  if p_data->>'source'='GitHub' and (content !~ '^[A-Za-z0-9_-]+/[A-Za-z0-9._-]+$'
    or content ~ '/[.]{1,2}$') then raise exception 'Enter owner/repository'; end if;
  if (select count(*) from aedrova_private.bud_missions where bud_id=p_bud)>=20
   then raise exception 'Mission limit reached'; end if;
  insert into aedrova_private.bud_missions(bud_id,workspace,objective,source,minutes,shared,specialist)
   values(p_bud,p_workspace,regexp_replace(trim(content),'[[:space:]]+',' ','g'),
    p_data->>'source',cadence,coalesce((p_data->>'shared')::boolean,false),
    coalesce(p_data->>'specialist','general'))
   on conflict do nothing;
  if not found then raise exception 'This mission already exists'; end if;
 elsif p_action in ('delegate','accept','decline','withdraw') then
  select * into mission from aedrova_private.bud_missions where id=target
    and workspace=p_workspace and shared for update;
  if not found then raise exception 'Shared mission unavailable' using errcode='42501'; end if;
  if p_action='delegate' then
   if mission.bud_id<>p_bud or mission.offered_to is not null or not mission.enabled then
    raise exception 'Only the owner can offer an active mission' using errcode='42501'; end if;
   select b.id into recipient from aedrova_private.personal_buds b
    join public.workspace_members u using(workspace_id,user_id)
    where b.workspace_id=p_workspace and b.user_id=(p_data->>'recipient')::uuid
     and b.id<>p_bud and u.role in ('owner','admin','member');
   if not found then raise exception 'Recipient unavailable' using errcode='42501'; end if;
   if (select count(*) from aedrova_private.bud_events where bud_id=p_bud
    and created_at>now()-interval '1 hour')>=50 then raise exception 'Delegation limit reached'; end if;
   update aedrova_private.bud_missions set offered_to=recipient where id=target;
   perform aedrova_private.notify_user((p_data->>'recipient')::uuid,p_workspace,
    'mission-offer:'||gen_random_uuid(),'bud.needs_attention','A shared mission needs an owner',
    'Open Missions to accept or decline.','My Bud',
    jsonb_build_object('workspace_id',p_workspace,'view','personal_bud'));
  elsif p_action='withdraw' and mission.bud_id=p_bud and mission.offered_to is not null then
   update aedrova_private.bud_missions set offered_to=null where id=target;
  elsif mission.offered_to=p_bud and p_action in ('accept','decline') then
   if p_action='accept' then
    if (select count(*) from aedrova_private.bud_missions where bud_id=p_bud)>=20
     then raise exception 'Mission limit reached'; end if;
    update aedrova_private.bud_missions set bud_id=p_bud,offered_to=null,
     lease=null where id=target;
   else
    update aedrova_private.bud_missions set offered_to=null where id=target;
   end if;
  else raise exception 'Offer unavailable' using errcode='42501'; end if;
  insert into aedrova_private.bud_events(bud_id,mission,shared,body)
   values(p_bud,target,true,mission.objective||' · '||case p_action
    when 'delegate' then 'Ownership offered' when 'accept' then 'Ownership accepted'
    when 'decline' then 'Ownership declined' else 'Offer withdrawn' end);
 elsif p_action in ('pause','resume','run','cancel') then
  if p_action='cancel' then
   delete from aedrova_private.bud_missions where id=target and bud_id=p_bud;
  else
   update aedrova_private.bud_missions set enabled=p_action<>'pause',
    due=greatest(now(),last_started+make_interval(mins=>least(minutes,15))),lease=null
    where id=target and bud_id=p_bud and (p_action='pause' or
     (p_action='resume' and not enabled) or (p_action='run' and enabled and lease is null));
  end if;
  if not found then raise exception 'Mission unavailable' using errcode='42501'; end if;
 elsif p_action='outcome' then
  if (select count(*) from aedrova_private.bud_events where bud_id=p_bud
   and created_at>now()-interval '1 hour')>=100 then raise exception 'Activity limit reached'; end if;
  if content is null or content not in ('Cancelled','Failed','No changes','Checks passed',
   'Review required','Completed') then raise exception 'Unknown outcome'; end if;
  insert into aedrova_private.bud_events(id,bud_id,shared,body)
   values(target,p_bud,false,'Main agent · '||content) on conflict(id) do nothing;
 elsif p_action='share' then
  if (select count(*) from aedrova_private.bud_events where bud_id=p_bud
   and created_at>now()-interval '1 hour')>=50 then raise exception 'Sharing limit reached'; end if;
  insert into aedrova_private.bud_events(bud_id,shared,body) values(p_bud,true,content);
 elsif p_action is distinct from 'activity' then raise exception 'Unknown action';
 end if;
 return jsonb_build_object(
  'members',(select coalesce(jsonb_agg(user_id),'[]') from public.workspace_members
   where workspace_id=p_workspace and user_id<>actor and role in ('owner','admin','member')),
  'directory',(select coalesce(jsonb_agg(x),'[]') from (
   select b.user_id,b.settings->>'name' as name,b.settings->>'character' as character,
    b.settings->>'color' as color from aedrova_private.personal_buds b
   join public.workspace_members u using(workspace_id,user_id)
   where b.workspace_id=p_workspace and u.role in ('owner','admin','member')
    and (b.user_id=actor or exists(select from aedrova_private.bud_events e where e.bud_id=b.id and e.shared)
     or exists(select from aedrova_private.bud_missions m where m.bud_id=b.id and m.shared))
   order by name,b.id limit 100) x),
  'missions',(select coalesce(jsonb_agg(x),'[]') from (
   select id,objective,specialist,method_version,source,shared,minutes,minutes/60.0 as hours,last_checked,checks,checked,unavailable,elapsed_ms,enabled,due,failures,bud_id=p_bud as mine,
    offered_to is not null as pending,coalesce(offered_to=p_bud,false) as offered,
    (select b.user_id from aedrova_private.personal_buds b where b.id=bud_id) as owner
   from aedrova_private.bud_missions where workspace=p_workspace and (shared or bud_id=p_bud)
   order by due,id limit 100) x),
  'events',(select coalesce(jsonb_agg(x),'[]') from (
   select e.id,e.created_at,e.shared,e.body,e.mission,b.settings->>'name' as author
   from aedrova_private.bud_events e join aedrova_private.personal_buds b on b.id=e.bud_id
   where b.workspace_id=p_workspace and (e.shared or b.id=p_bud)
   order by e.created_at desc limit 100) x));
end $$;
revoke all on function public.personal_work(uuid,uuid,text,jsonb) from public,anon;
grant execute on function public.personal_work(uuid,uuid,text,jsonb) to authenticated;

create or replace function public.personal_mission_tick(p_lease uuid,p_result jsonb default null)
returns jsonb language plpgsql security definer set search_path='' as $$
declare job aedrova_private.bud_missions; changed boolean; owner_id uuid;
begin
 if p_lease is null then raise exception 'Lease required'; end if;
 select m.* into job from aedrova_private.bud_missions m
 join aedrova_private.personal_buds b on m.bud_id=b.id and m.workspace=b.workspace_id
 join public.workspace_members u using(workspace_id,user_id)
 where u.role in ('owner','admin','member') and (b.settings->'capabilities')?'research' and m.enabled and
 case when p_result is null then m.due<=now() else m.lease=p_lease and m.due>now() end
 order by m.due limit 1 for update of m skip locked;
 if not found then return null; end if;
 if p_result is null then
  update aedrova_private.bud_missions set lease=p_lease,last_started=now(),due=now()+interval '5 minutes' where id=job.id;
  return jsonb_build_object('source',job.source,'objective',job.objective,'seen',job.seen,'page_state',job.page_state,
    'context',case when not job.shared then (select settings->>'instructions'
     from aedrova_private.personal_buds where id=job.bud_id) else '' end,
    'specialist',job.specialist,'method_version',job.method_version);
 end if;
 changed:=coalesce((p_result->>'novel')::boolean,true) and p_result?'fingerprint' and job.fingerprint is distinct from p_result->>'fingerprint';
 update aedrova_private.bud_missions set lease=null,
  last_checked=now(),checks=checks+1,elapsed_ms=(p_result->>'elapsed_ms')::int,
  checked=coalesce((p_result->>'checked')::int,case when p_result?'fingerprint' then 1 else 0 end),
  unavailable=coalesce((p_result->>'unavailable')::int,case when p_result?'fingerprint' then 0
   when source in ('Cross-source','Startup opportunities') then 3 else 1 end),
  page_state=coalesce(p_result->'page_state',page_state),
  seen=coalesce(p_result->'seen',seen),
  fingerprint=coalesce(p_result->>'fingerprint',fingerprint),
  failures=case when p_result?'fingerprint' then 0 else failures+1 end,
  due=case when p_result?'fingerprint' then greatest(now(),last_started+make_interval(mins=>minutes))
   else now()+make_interval(mins=>least(360,least(minutes,15)*(1<<least(7,failures)))) end where id=job.id;
 if changed or job.checks=0 or (job.failures=0)<>(p_result?'fingerprint') then
 insert into aedrova_private.bud_events(bud_id,mission,shared,body)
 values(job.bud_id,job.id,job.shared,job.objective||E'\n'||case
  when changed then p_result->>'body' when p_result?'fingerprint' then 'No change.'
  else 'Source unavailable. A retry is scheduled.' end);
 end if;
 if changed and p_result->>'body'<>'No matches yet.' then
  if not job.shared then
   insert into aedrova_private.bud_mail(id,bud_id,role,body,specialist)
    values(p_lease,job.bud_id,'assistant',job.objective||E'\n\n'||(p_result->>'body'),job.specialist);
  end if;
  select user_id into owner_id from aedrova_private.personal_buds where id=job.bud_id;
  perform aedrova_private.notify_user(owner_id,job.workspace,'personal-mission:'||p_lease,
   'bud.findings','Your Bud found an update','Open Missions to review the sources.','My Bud',
   jsonb_build_object('workspace_id',job.workspace,'view','personal_bud'));
 end if;
 return to_jsonb(changed);
end $$;
revoke all on function public.personal_mission_tick(uuid,jsonb) from public,anon,authenticated;
do $$ begin
 if exists(select from pg_roles where rolname='aedrova_website') then
  grant execute on function public.personal_mission_tick(uuid,jsonb) to aedrova_website;
 end if;
end $$;
notify pgrst,'reload schema';
commit;
