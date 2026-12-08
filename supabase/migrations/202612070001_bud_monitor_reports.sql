begin;

-- A Bud's daily update (or the notice that it could not run) is posted by the website
-- backend into the workspace's #general conversation, as a shared Bud reply with no prompt.
--
-- Apply migrations in version order. 202612040001_bud_introductions.sql, if used, must be
-- applied before this one: this migration rebuilds agent_reply_history_read and keeps the
-- introduction clause only when aedrova_private.is_bud_introduction(uuid) already exists.
-- Applying that migration afterwards would drop the monitor-report clause again.

create table public.bud_monitor_reports (
 reply_id uuid primary key references public.agent_reply_history(id) on delete cascade,
 dot_id uuid not null references public.workspace_dots(id) on delete cascade,
 created_at timestamptz not null default clock_timestamp()
);
create index bud_monitor_reports_dot on public.bud_monitor_reports(dot_id);
alter table public.bud_monitor_reports enable row level security;
revoke all on public.bud_monitor_reports from public, anon, authenticated;

create function aedrova_private.is_bud_monitor_report(p_reply uuid) returns boolean
language sql stable security definer set search_path='' as $$
 select exists(select 1 from public.bud_monitor_reports r where r.reply_id=p_reply)
$$;
revoke all on function aedrova_private.is_bud_monitor_report(uuid) from public,anon;
grant execute on function aedrova_private.is_bud_monitor_report(uuid) to authenticated;

-- Shared replies are readable beside their prompt. A daily update (and an introduction,
-- when that migration is present) has no prompt. Every other condition is unchanged.
do $$
declare introductions text := case
 when to_regprocedure('aedrova_private.is_bud_introduction(uuid)') is not null
 then ' or aedrova_private.is_bud_introduction(agent_reply_history.id)' else '' end;
begin
 execute format($policy$alter policy agent_reply_history_read on public.agent_reply_history using (
 (author_id=(select auth.uid()) or (shared and (exists (
   select 1 from public.messages p where p.id=agent_reply_history.prompt_id and p.unsent_at is null
 ) or (agent_reply_history.prompt_id is null and (
   aedrova_private.is_bud_monitor_report(agent_reply_history.id)%s)))))
 and aedrova_private.member_role(workspace_id) in ('owner','admin','member')
 and aedrova_private.can_read_channel(channel_id)
 and not exists(select 1 from unnest(source_channels) s(id) where not aedrova_private.can_read_channel(s.id))
 and (parent_id is null or exists(select 1 from public.messages m
    where m.id=agent_reply_history.parent_id and m.unsent_at is null))
)$policy$, introductions);
end $$;

-- Refusals: 42501 not a member (or a private #general the owner is not in), P0002 Bud
-- unavailable, AB404 no #general conversation (a custom code: P0003 is too_many_rows),
-- 22023 invalid post, 23505 the id was already used differently.
create function public.post_bud_monitor_report(p_id uuid,p_workspace uuid,p_dot uuid,
 p_owner uuid,p_body text,p_avatar jsonb) returns uuid
language plpgsql security definer set search_path='' as $$
declare bud public.workspace_dots; general uuid; existing public.agent_reply_history;
begin
 if coalesce((select m.role from public.workspace_members m
  where m.workspace_id=p_workspace and m.user_id=p_owner),'') not in ('owner','admin','member') then
  raise exception 'This person is no longer a member of the workspace' using errcode='42501';
 end if;
 select * into bud from public.workspace_dots d
  where d.id=p_dot and d.workspace_id=p_workspace and d.deleted_at is null;
 if not found then
  raise exception 'This Bud is no longer available in this workspace' using errcode='P0002';
 end if;
 if p_id is null or p_body is null or length(btrim(p_body)) not between 1 and 8000
  or p_avatar is null or jsonb_typeof(p_avatar)<>'object' or octet_length(p_avatar::text)>1024 then
  raise exception 'Invalid Bud daily update' using errcode='22023';
 end if;
 if p_body ~ '(sb_secret_|sk-(proj-|ant-)|[sr]k_(live|test)_|whsec_|gh[pousr]_)[A-Za-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY-----' then
  raise exception 'Remove credentials before posting a Bud daily update' using errcode='22023';
 end if;
 select c.id into general from public.channels c
  where c.workspace_id=p_workspace and c.name='general';
 if not found then
  raise exception 'This workspace has no general conversation' using errcode='AB404';
 end if;
 if exists(select 1 from public.channels c where c.id=general and c.private)
  and not exists(select 1 from public.channel_members cm
   where cm.channel_id=general and cm.user_id=p_owner) then
  raise exception 'This person cannot read the general conversation' using errcode='42501';
 end if;
 perform pg_advisory_xact_lock(hashtextextended('bud-monitor-report:'||p_id::text,0));
 select * into existing from public.agent_reply_history where id=p_id;
 if found then
  if existing.workspace_id<>p_workspace or existing.channel_id<>general
   or existing.author_id<>p_owner or existing.body<>btrim(p_body)
   or not exists(select 1 from public.bud_monitor_reports r where r.reply_id=p_id and r.dot_id=p_dot) then
   raise exception 'Message identity conflict' using errcode='23505';
  end if;
  return existing.id;
 end if;
 insert into public.agent_reply_history(id,workspace_id,channel_id,author_id,parent_id,prompt_id,
  agent_name,body,bud_avatar,source_channels,shared)
 values(p_id,p_workspace,general,p_owner,null,null,bud.name,btrim(p_body),p_avatar,
  array[general],true);
 insert into public.bud_monitor_reports(reply_id,dot_id) values(p_id,p_dot);
 perform aedrova_private.wake_channel_peers(general,p_owner);
 return p_id;
end $$;

revoke all on function public.post_bud_monitor_report(uuid,uuid,uuid,uuid,text,jsonb)
 from public,anon,authenticated;
do $$ begin
 if exists(select 1 from pg_roles where rolname='aedrova_website') then
  grant execute on function public.post_bud_monitor_report(uuid,uuid,uuid,uuid,text,jsonb)
   to aedrova_website;
 end if;
end $$;
notify pgrst, 'reload schema';
commit;
