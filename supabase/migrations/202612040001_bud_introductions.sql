begin;

-- A new Bud introduces itself once, in a conversation everyone in it can read.
create table public.bud_introductions (
 dot_id uuid primary key references public.workspace_dots(id) on delete cascade,
 reply_id uuid not null references public.agent_reply_history(id) on delete cascade,
 created_at timestamptz not null default clock_timestamp()
);
alter table public.bud_introductions enable row level security;
revoke all on public.bud_introductions from public, anon, authenticated;

create function aedrova_private.is_bud_introduction(p_reply uuid) returns boolean
language sql stable security definer set search_path='' as $$
 select exists(select 1 from public.bud_introductions i where i.reply_id=p_reply)
$$;
revoke all on function aedrova_private.is_bud_introduction(uuid) from public,anon;
grant execute on function aedrova_private.is_bud_introduction(uuid) to authenticated;

-- Shared replies were only readable beside their prompt. An introduction has no prompt.
alter policy agent_reply_history_read on public.agent_reply_history using (
 (author_id=(select auth.uid()) or (shared and (exists (
   select 1 from public.messages p where p.id=agent_reply_history.prompt_id and p.unsent_at is null
 ) or (agent_reply_history.prompt_id is null and aedrova_private.is_bud_introduction(agent_reply_history.id)))))
 and aedrova_private.member_role(workspace_id) in ('owner','admin','member')
 and aedrova_private.can_read_channel(channel_id)
 and not exists(select 1 from unnest(source_channels) s(id) where not aedrova_private.can_read_channel(s.id))
 and (parent_id is null or exists(select 1 from public.messages m
    where m.id=agent_reply_history.parent_id and m.unsent_at is null))
);

create function public.post_bud_introduction(p_id uuid,p_workspace uuid,p_channel uuid,
 p_dot uuid,p_body text,p_avatar jsonb) returns uuid
language plpgsql security definer set search_path='' as $$
declare requester uuid := aedrova_private.require_user(); bud public.workspace_dots; existing uuid;
begin
 if coalesce(aedrova_private.member_role(p_workspace),'') not in ('owner','admin') then
  raise exception 'Only workspace owners and admins can introduce a Bud' using errcode='42501';
 end if;
 select * into bud from public.workspace_dots d
  where d.id=p_dot and d.workspace_id=p_workspace and d.deleted_at is null
  for update;
 if not found or not exists(select 1 from public.channels c where c.id=p_channel
  and c.workspace_id=p_workspace and aedrova_private.can_read_channel(c.id)) then
  raise exception 'Bud introduction requires the Bud and the conversation' using errcode='42501';
 end if;
 select reply_id into existing from public.bud_introductions where dot_id=p_dot;
 if found then return existing; end if;
 if p_id is null or p_body is null or length(btrim(p_body)) not between 1 and 600
  or p_avatar is null or jsonb_typeof(p_avatar)<>'object' or octet_length(p_avatar::text)>1024 then
  raise exception 'Invalid Bud introduction' using errcode='22023';
 end if;
 if p_body ~ '(sb_secret_|sk-(proj-|ant-)|[sr]k_(live|test)_|whsec_|gh[pousr]_)[A-Za-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY-----' then
  raise exception 'Remove credentials before introducing a Bud' using errcode='22023';
 end if;
 insert into public.agent_reply_history(id,workspace_id,channel_id,author_id,parent_id,prompt_id,
  agent_name,body,bud_avatar,source_channels,shared)
 values(p_id,p_workspace,p_channel,requester,null,null,bud.name,btrim(p_body),p_avatar,
  array[p_channel],true);
 insert into public.bud_introductions(dot_id,reply_id) values(p_dot,p_id);
 perform aedrova_private.wake_channel_peers(p_channel,requester);
 return p_id;
end $$;

revoke all on function public.post_bud_introduction(uuid,uuid,uuid,uuid,text,jsonb) from public,anon;
grant execute on function public.post_bud_introduction(uuid,uuid,uuid,uuid,text,jsonb) to authenticated;
notify pgrst, 'reload schema';
commit;
