begin;
alter table aedrova_private.bud_missions drop constraint bud_missions_source_check,
 add constraint bud_missions_source_check check(source in
 ('Hacker News','GitHub','Cross-source','Research papers','Open source','Public page',
 'Startup opportunities','Web discovery','Public web'));
create table aedrova_private.watch_dispatch (
 ticket uuid primary key default gen_random_uuid(),
 created_at timestamptz not null default now(),
 accepted_at timestamptz,
 request_id bigint
);
alter table aedrova_private.watch_dispatch enable row level security;
revoke all on aedrova_private.watch_dispatch from public,anon,authenticated;
create function public.accept_bud_dispatch(p_ticket uuid) returns boolean
language plpgsql security definer set search_path='' as $$
begin
 update aedrova_private.watch_dispatch set accepted_at=now() where ticket=p_ticket
 and accepted_at is null and created_at>now()-interval '4 minutes';
 return found;
end $$;
revoke all on function public.accept_bud_dispatch(uuid) from public,anon,authenticated;
do $$ begin
 if exists(select from pg_roles where rolname='aedrova_website') then
  grant execute on function public.accept_bud_dispatch(uuid) to aedrova_website;
 end if;
end $$;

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
    'context',case when not job.shared then (select concat_ws(E'\n', settings->'capabilities'->>'research', settings->>'instructions')
     from aedrova_private.personal_buds where id=job.bud_id) else '' end,
    'specialist',job.specialist,'method_version',job.method_version);
 end if;
 changed:=coalesce((p_result->>'novel')::boolean,true) and p_result?'fingerprint' and job.fingerprint is distinct from p_result->>'fingerprint';
 update aedrova_private.bud_missions set lease=null,
  last_checked=now(),checks=checks+1,elapsed_ms=(p_result->>'elapsed_ms')::int,
  checked=coalesce((p_result->>'checked')::int,case when p_result?'fingerprint' then 1 else 0 end),
  unavailable=coalesce((p_result->>'unavailable')::int,case when p_result?'fingerprint' then 0
   when source='Public web' then 5 when source in ('Cross-source','Startup opportunities') then 3 else 1 end),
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
