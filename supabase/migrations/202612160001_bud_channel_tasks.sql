begin;

-- A Bud mentioned in a channel can start a task. The website backend (role aedrova_website)
-- mirrors the task's state into this table and posts its answer beside the mention. Apply
-- after 202612070001_bud_monitor_reports.sql: the answer is an ordinary shared Bud reply with a
-- prompt, so the existing agent_reply_history_read policy already decides who sees it.

alter table public.agent_reply_history add column cards jsonb not null default '[]'::jsonb
 check (jsonb_typeof(cards)='array' and jsonb_array_length(cards)<=4);

-- The app reads replies through this view. A column added at the end keeps the old ones intact.
create or replace view public.my_agent_replies with (security_invoker=true) as
 select id,workspace_id,channel_id,author_id,parent_id,prompt_id,agent_name,body,bud_avatar,created_at,cards
 from public.agent_reply_history
 union all
 select w.id,w.workspace_id,w.channel_id,w.author_id,null::uuid,null::uuid,
  w.agent_name,w.body,null::jsonb,w.created_at,'[]'::jsonb
 from public.shared_agent_work w
 where w.author_id=(select auth.uid()) and not exists(
  select 1 from public.agent_reply_history r where r.id=w.id
 );

create table public.bud_channel_tasks (
 task_id uuid primary key,
 workspace_id uuid not null references public.workspaces(id) on delete cascade,
 channel_id uuid not null references public.channels(id) on delete cascade,
 parent_id uuid references public.messages(id) on delete cascade,
 prompt_id uuid not null references public.messages(id) on delete cascade,
 dot_id uuid not null references public.workspace_dots(id) on delete cascade,
 author_id uuid not null references auth.users(id) on delete cascade,
 state text not null check (state in ('queued','working','needs_approval','needs_app','done','failed','stopped')),
 created_at timestamptz not null default clock_timestamp(),
 updated_at timestamptz not null default clock_timestamp()
);
create index bud_channel_tasks_recent on public.bud_channel_tasks(channel_id,updated_at desc);
create index bud_channel_tasks_prompt on public.bud_channel_tasks(prompt_id);
alter table public.bud_channel_tasks enable row level security;
revoke all on public.bud_channel_tasks from public,anon,authenticated;
grant select on public.bud_channel_tasks to authenticated;
create policy bud_channel_tasks_read on public.bud_channel_tasks for select to authenticated
 using (aedrova_private.member_role(workspace_id) in ('owner','admin','member')
 and aedrova_private.can_read_channel(channel_id)
 and exists(select 1 from public.messages p where p.id=bud_channel_tasks.prompt_id and p.unsent_at is null));

-- can_read_channel for a named person, for the backend, which has no signed-in caller.
create function aedrova_private.user_can_read_channel(p_channel uuid,p_user uuid) returns boolean
language sql stable security definer set search_path='' as $$
 select exists(select 1 from public.channels ch
  join public.workspace_members m on m.workspace_id=ch.workspace_id and m.user_id=p_user
  where ch.id=p_channel and ((not ch.private and m.role<>'guest') or exists(
   select 1 from public.channel_members cm where cm.channel_id=ch.id and cm.user_id=m.user_id)))
$$;
revoke all on function aedrova_private.user_can_read_channel(uuid,uuid) from public,anon,authenticated;

-- Where a mention is, who sent it, and whether this person may read there. Null when the
-- message is not in this workspace.
create function public.bud_channel_access(p_workspace uuid,p_user uuid,p_prompt uuid) returns jsonb
language sql stable security definer set search_path='' as $$
 select jsonb_build_object('channel',m.channel_id,'thread',m.parent_id,'sender',m.sender_id,
  'unsent',m.unsent_at is not null,
  'readable',coalesce((select w.role from public.workspace_members w
    where w.workspace_id=p_workspace and w.user_id=p_user),'') in ('owner','admin','member')
   and aedrova_private.user_can_read_channel(m.channel_id,p_user))
 from public.messages m join public.channels c on c.id=m.channel_id
 where m.id=p_prompt and c.workspace_id=p_workspace
$$;

-- Refusals: 42501 not a member or cannot read the channel, P0002 Bud or mention unavailable,
-- 22023 invalid state, 23505 the task already belongs to another mention.
create function public.set_bud_channel_task(p_task uuid,p_workspace uuid,p_dot uuid,p_user uuid,
 p_prompt uuid,p_state text) returns void
language plpgsql security definer set search_path='' as $$
declare msg public.messages; existing public.bud_channel_tasks;
begin
 if p_task is null or p_state is null
  or p_state not in ('queued','working','needs_approval','needs_app','done','failed','stopped') then
  raise exception 'Invalid channel task state' using errcode='22023';
 end if;
 select m.* into msg from public.messages m join public.channels c on c.id=m.channel_id
  where m.id=p_prompt and c.workspace_id=p_workspace;
 if not found then
  raise exception 'This message is no longer available' using errcode='P0002';
 end if;
 perform pg_advisory_xact_lock(hashtextextended('bud-channel-task:'||p_task::text,0));
 select * into existing from public.bud_channel_tasks where task_id=p_task;
 if found then
  if existing.workspace_id<>p_workspace or existing.prompt_id<>p_prompt or existing.dot_id<>p_dot then
   raise exception 'Task identity conflict' using errcode='23505';
  end if;
  update public.bud_channel_tasks set state=p_state,updated_at=clock_timestamp() where task_id=p_task;
 else
  if coalesce((select w.role from public.workspace_members w
   where w.workspace_id=p_workspace and w.user_id=p_user),'') not in ('owner','admin','member')
   or not aedrova_private.user_can_read_channel(msg.channel_id,p_user) then
   raise exception 'This person cannot read this conversation' using errcode='42501';
  end if;
  if not exists(select 1 from public.workspace_dots d
   where d.id=p_dot and d.workspace_id=p_workspace and d.deleted_at is null) then
   raise exception 'This Bud is no longer available in this workspace' using errcode='P0002';
  end if;
  insert into public.bud_channel_tasks(task_id,workspace_id,channel_id,parent_id,prompt_id,dot_id,author_id,state)
  values(p_task,p_workspace,msg.channel_id,msg.parent_id,p_prompt,p_dot,p_user,p_state);
 end if;
 -- Wake every reader, the asker included: the all-zero id is nobody.
 perform aedrova_private.wake_channel_peers(msg.channel_id,'00000000-0000-0000-0000-000000000000');
end $$;

-- Refusals: 42501 not a member or cannot read, P0002 Bud or mention unavailable, 55000 the
-- mention was unsent, 22023 invalid post, 23505 the id was already used differently.
create function public.post_bud_channel_reply(p_id uuid,p_workspace uuid,p_dot uuid,p_user uuid,
 p_prompt uuid,p_body text,p_avatar jsonb,p_cards jsonb) returns uuid
language plpgsql security definer set search_path='' as $$
declare bud public.workspace_dots; msg public.messages; existing public.agent_reply_history;
begin
 if p_id is null or p_body is null or length(btrim(p_body)) not between 1 and 8000
  or p_avatar is null or jsonb_typeof(p_avatar)<>'object' or octet_length(p_avatar::text)>1024
  or p_cards is null or jsonb_typeof(p_cards)<>'array' or jsonb_array_length(p_cards)>4 then
  raise exception 'Invalid Bud answer' using errcode='22023';
 end if;
 if exists(select 1 from jsonb_array_elements(p_cards) c
  where jsonb_typeof(c)<>'object' or coalesce(c->>'url','') !~ '^https://docs\.google\.com/') then
  raise exception 'Invalid file card' using errcode='22023';
 end if;
 if p_body ~ '(sb_secret_|sk-(proj-|ant-)|[sr]k_(live|test)_|whsec_|gh[pousr]_)[A-Za-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY-----' then
  raise exception 'Remove credentials before posting a Bud answer' using errcode='22023';
 end if;
 select m.* into msg from public.messages m join public.channels c on c.id=m.channel_id
  where m.id=p_prompt and c.workspace_id=p_workspace;
 if not found then
  raise exception 'This message is no longer available' using errcode='P0002';
 end if;
 if coalesce((select w.role from public.workspace_members w
  where w.workspace_id=p_workspace and w.user_id=p_user),'') not in ('owner','admin','member')
  or not aedrova_private.user_can_read_channel(msg.channel_id,p_user) then
  raise exception 'This person cannot read this conversation' using errcode='42501';
 end if;
 select * into bud from public.workspace_dots d
  where d.id=p_dot and d.workspace_id=p_workspace and d.deleted_at is null;
 if not found then
  raise exception 'This Bud is no longer available in this workspace' using errcode='P0002';
 end if;
 perform pg_advisory_xact_lock(hashtextextended('bud-channel-reply:'||p_id::text,0));
 select * into existing from public.agent_reply_history where id=p_id;
 if found then
  if existing.workspace_id<>p_workspace or existing.channel_id<>msg.channel_id
   or existing.author_id<>p_user or existing.prompt_id is distinct from p_prompt
   or existing.body<>btrim(p_body) or existing.cards<>p_cards then
   raise exception 'Message identity conflict' using errcode='23505';
  end if;
  return existing.id;
 end if;
 if msg.unsent_at is not null then
  raise exception 'The message was unsent' using errcode='55000';
 end if;
 insert into public.agent_reply_history(id,workspace_id,channel_id,author_id,parent_id,prompt_id,
  agent_name,body,bud_avatar,source_channels,shared,cards)
 values(p_id,p_workspace,msg.channel_id,p_user,msg.parent_id,p_prompt,bud.name,btrim(p_body),
  p_avatar,array[msg.channel_id],true,p_cards);
 perform aedrova_private.wake_channel_peers(msg.channel_id,p_user);
 return p_id;
end $$;

revoke all on function public.bud_channel_access(uuid,uuid,uuid) from public,anon,authenticated;
revoke all on function public.set_bud_channel_task(uuid,uuid,uuid,uuid,uuid,text) from public,anon,authenticated;
revoke all on function public.post_bud_channel_reply(uuid,uuid,uuid,uuid,uuid,text,jsonb,jsonb)
 from public,anon,authenticated;
do $$ begin
 if exists(select 1 from pg_roles where rolname='aedrova_website') then
  grant execute on function public.bud_channel_access(uuid,uuid,uuid) to aedrova_website;
  grant execute on function public.set_bud_channel_task(uuid,uuid,uuid,uuid,uuid,text) to aedrova_website;
  grant execute on function public.post_bud_channel_reply(uuid,uuid,uuid,uuid,uuid,text,jsonb,jsonb)
   to aedrova_website;
 end if;
end $$;
notify pgrst, 'reload schema';
commit;
