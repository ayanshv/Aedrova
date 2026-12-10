begin;

-- Desktop notification records: one row per person per event, read and dismissed state that
-- follows the person across devices, and a feed that joins these with the existing chat
-- notifications (mentions, direct messages, replies). Nothing here sends a banner: each
-- device decides that locally. Rows expire after 90 days.
--
-- Access: people read and change only their own rows, only through the functions below,
-- and only for workspaces they are still a member of (guests excluded) and channels they
-- can still read.

create table public.user_notifications (
 id bigint generated always as identity primary key,
 user_id uuid not null references auth.users(id) on delete cascade,
 workspace_id uuid references public.workspaces(id) on delete cascade,
 key text not null check (length(key) between 1 and 200),
 type text not null check (type in (
  'ai.build_done','ai.task_done','ai.error','ai.needs_approval','ai.tests_done',
  'ai.needs_input','ai.long_done',
  'bud.task_done','bud.findings','bud.needs_attention','bud.issue',
  'people.mention','people.message','people.assignment','people.review','people.invite',
  'people.decision',
  'workspace.deploy_done','workspace.deploy_failed','workspace.integration',
  'workspace.status','workspace.approval')),
 title text not null check (length(btrim(title)) between 1 and 200),
 body text not null default '' check (length(body)<=600),
 source text not null default '' check (length(source)<=80),
 destination jsonb not null default '{}'::jsonb
  check (jsonb_typeof(destination)='object' and length(destination::text)<=2000),
 priority text not null default 'normal' check (priority in ('normal','important','critical')),
 created_at timestamptz not null default clock_timestamp(),
 read_at timestamptz,
 dismissed_at timestamptz,
 expires_at timestamptz not null default clock_timestamp()+interval '90 days',
 unique (user_id,key)
);
create index user_notifications_recent on public.user_notifications(user_id,created_at desc);
create index user_notifications_expiry on public.user_notifications(expires_at);
alter table public.user_notifications enable row level security;
revoke all on public.user_notifications from public,anon,authenticated;

-- Chat notifications gain a dismissed state, so dismissing on one device hides it on all.
alter table public.chat_notifications add column if not exists dismissed_at timestamptz;

-- Wakes every signed-in device of one person; they fetch the feed themselves.
create function aedrova_private.wake_user(p_user uuid) returns void
language sql security definer set search_path='' as $$
 select realtime.send('{}'::jsonb,'refresh','user:'||p_user::text,true)
$$;
revoke all on function aedrova_private.wake_user(uuid) from public,anon,authenticated;

-- Server-side events call this. A workspace notification for someone who is not a full
-- member of that workspace is dropped, never stored.
create function aedrova_private.notify_user(p_user uuid,p_workspace uuid,p_key text,
 p_type text,p_title text,p_body text,p_source text,p_destination jsonb,
 p_priority text default 'normal') returns void
language plpgsql security definer set search_path='' as $$
begin
 if p_user is null then return; end if;
 if p_workspace is not null and not exists(select 1 from public.workspace_members m
  where m.workspace_id=p_workspace and m.user_id=p_user and m.role in ('owner','admin','member'))
 then return; end if;
 insert into public.user_notifications(user_id,workspace_id,key,type,title,body,source,
  destination,priority)
 values(p_user,p_workspace,left(p_key,200),p_type,left(btrim(p_title),200),
  left(coalesce(p_body,''),600),left(coalesce(p_source,''),80),
  coalesce(p_destination,'{}'::jsonb),p_priority)
 on conflict (user_id,key) do nothing;
 if found then perform aedrova_private.wake_user(p_user); end if;
end $$;
revoke all on function aedrova_private.notify_user(uuid,uuid,text,text,text,text,text,jsonb,text)
 from public,anon,authenticated;

-- The desktop records events that happen on the device (a build finished, the agent needs
-- approval) so the person's other devices show them in their notification center. A person
-- can only ever write notifications for themselves.
create function public.record_notification(p_data jsonb) returns void
language plpgsql security definer set search_path='' as $$
declare u uuid:=aedrova_private.require_user(); w uuid; ty text:=p_data->>'type';
 pr text:=coalesce(p_data->>'priority','normal'); dest jsonb:=coalesce(p_data->'destination','{}');
begin
 perform aedrova_private.check_user_budget('notification-record',300,3600);
 if p_data is null or jsonb_typeof(p_data)<>'object'
  or coalesce(length(p_data->>'key'),0) not between 1 and 200
  or coalesce(length(btrim(p_data->>'title')),0) not between 1 and 200
  or ty is null or ty like 'people.%' or ty like 'workspace.deploy%'
  or pr not in ('normal','important','critical') or jsonb_typeof(dest)<>'object'
 then raise exception 'Invalid notification' using errcode='22023'; end if;
 w:=nullif(p_data->>'workspace_id','')::uuid;
 if w is not null and coalesce(aedrova_private.member_role(w),'') not in ('owner','admin','member')
 then raise exception 'Not allowed' using errcode='42501'; end if;
 delete from public.user_notifications where user_id=u and expires_at<now();
 insert into public.user_notifications(user_id,workspace_id,key,type,title,body,source,
  destination,priority,read_at,dismissed_at)
 values(u,w,p_data->>'key',ty,left(btrim(p_data->>'title'),200),
  left(coalesce(p_data->>'body',''),600),left(coalesce(p_data->>'source',''),80),dest,pr,
  case when (p_data->>'read')::boolean then now() end,
  case when (p_data->>'dismissed')::boolean then now() end)
 on conflict (user_id,key) do nothing;
 if found then perform aedrova_private.wake_user(u); end if;
end $$;

-- The newest notifications for the signed-in person across the workspaces they can see.
create function public.notification_feed(p_since timestamptz default null) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare u uuid:=aedrova_private.require_user();
 since timestamptz:=greatest(coalesce(p_since,now()-interval '14 days'),now()-interval '30 days');
 own jsonb; chat jsonb;
begin
 select coalesce(jsonb_agg(x order by x->>'created_at' desc),'[]'::jsonb) into own from (
  select jsonb_build_object('id',n.id,'key',n.key,'type',n.type,'title',n.title,'body',n.body,
   'source',n.source,'workspace_id',n.workspace_id,'destination',n.destination,
   'priority',n.priority,'created_at',n.created_at,'read',n.read_at is not null,
   'dismissed',n.dismissed_at is not null) as x
  from public.user_notifications n
  where n.user_id=u and n.created_at>=since and n.expires_at>now()
   and (n.workspace_id is null
    or aedrova_private.member_role(n.workspace_id) in ('owner','admin','member'))
   and (n.destination->>'channel_id' is null
    or aedrova_private.can_read_channel((n.destination->>'channel_id')::uuid))
  order by n.created_at desc limit 150) t;
 select coalesce(jsonb_agg(x order by x->>'created_at' desc),'[]'::jsonb) into chat from (
  select jsonb_build_object('id','chat:'||n.id,'key','chat:'||n.id,'chat_kind',n.kind,
   'title',case n.kind
     when 'mention' then coalesce(nullif(left(a.raw_user_meta_data->>'full_name',80),''),'Someone')
      ||' mentioned you'
     when 'dm' then coalesce(nullif(left(a.raw_user_meta_data->>'full_name',80),''),'Someone')
      ||' sent you a message'
     when 'reply' then coalesce(nullif(left(a.raw_user_meta_data->>'full_name',80),''),'Someone')
      ||' replied in a thread'
     else 'New message in #'||c.name end,
   'body',left(regexp_replace(m.body,'<@[0-9a-fA-F-]+\|([^>]*)>','@\1','g'),300),
   'source',coalesce(nullif(left(a.raw_user_meta_data->>'full_name',80),''),'Someone'),
   'actor_id',m.sender_id,'workspace_id',c.workspace_id,
   'destination',jsonb_strip_nulls(jsonb_build_object('workspace_id',c.workspace_id,
     'channel_id',c.id,'thread_id',m.parent_id,'message_id',m.id)),
   'priority',case when n.kind in ('mention','dm') then 'important' else 'normal' end,
   'created_at',n.created_at,'read',n.seen_at is not null,
   'dismissed',n.dismissed_at is not null) as x
  from public.chat_notifications n
  join public.messages m on m.id=n.message_id
  join public.channels c on c.id=m.channel_id
  left join auth.users a on a.id=m.sender_id
  where n.user_id=u and n.created_at>=since and m.unsent_at is null
   and aedrova_private.member_role(c.workspace_id) in ('owner','admin','member')
   and aedrova_private.can_read_channel(c.id)
  order by n.created_at desc limit 150) t;
 return jsonb_build_object('notifications',own||chat);
end $$;

-- Mark read or dismiss, on every device. Keys are this person's own; others are ignored.
create function public.notification_action(p_action text,p_keys text[]) returns void
language plpgsql security definer set search_path='' as $$
declare u uuid:=aedrova_private.require_user();
begin
 perform aedrova_private.check_user_budget('notification-action',600,3600);
 if p_action not in ('read','dismiss') or p_keys is null or cardinality(p_keys)>500 then
  raise exception 'Invalid notification action' using errcode='22023'; end if;
 update public.user_notifications set read_at=coalesce(read_at,now()),
  dismissed_at=case when p_action='dismiss' then coalesce(dismissed_at,now()) else dismissed_at end
  where user_id=u and key=any(p_keys);
 update public.chat_notifications set seen_at=coalesce(seen_at,now()),
  dismissed_at=case when p_action='dismiss' then coalesce(dismissed_at,now()) else dismissed_at end
  where user_id=u and ('chat:'||id)=any(p_keys);
 perform aedrova_private.wake_user(u);
end $$;

revoke all on function public.record_notification(jsonb),public.notification_feed(timestamptz),
 public.notification_action(text,text[]) from public,anon;
grant execute on function public.record_notification(jsonb),public.notification_feed(timestamptz),
 public.notification_action(text,text[]) to authenticated;

-- Server events --------------------------------------------------------------------------

-- A Bud's background task posted its answer (written by the task worker, not by the person).
create function aedrova_private.notify_bud_reply() returns trigger
language plpgsql security definer set search_path='' as $$
declare d record;
begin
 if new.role<>'assistant' or auth.uid() is not distinct from new.user_id then return null; end if;
 select id,workspace_id,name into d from public.workspace_dots where id=new.bud_id;
 if not found then return null; end if;
 perform aedrova_private.notify_user(new.user_id,d.workspace_id,'bud-reply:'||new.id,
  'bud.task_done',d.name||' finished your task',left(new.body,300),d.name,
  jsonb_build_object('workspace_id',d.workspace_id,'bud_id',d.id));
 return null;
end $$;
revoke all on function aedrova_private.notify_bud_reply() from public,anon,authenticated;
create trigger notify_bud_reply after insert on public.bud_messages
 for each row execute function aedrova_private.notify_bud_reply();

-- A Bud's daily update: the person who added the Bud hears about it.
create function aedrova_private.notify_bud_report() returns trigger
language plpgsql security definer set search_path='' as $$
declare d record; r record;
begin
 select id,workspace_id,name,created_by into d from public.workspace_dots where id=new.dot_id;
 select channel_id,body into r from public.agent_reply_history where id=new.reply_id;
 if d.created_by is null then return null; end if;
 perform aedrova_private.notify_user(d.created_by,d.workspace_id,'bud-report:'||new.reply_id,
  'bud.findings',d.name||' posted its daily update',left(coalesce(r.body,''),300),d.name,
  jsonb_strip_nulls(jsonb_build_object('workspace_id',d.workspace_id,'channel_id',r.channel_id)));
 return null;
end $$;
revoke all on function aedrova_private.notify_bud_report() from public,anon,authenticated;
create trigger notify_bud_report after insert on public.bud_monitor_reports
 for each row execute function aedrova_private.notify_bud_report();

-- An invitation to someone who already has an Aedrova account. They are not a member yet,
-- so the notification carries no workspace and opens their invitations, not the workspace.
create function aedrova_private.notify_invitation() returns trigger
language plpgsql security definer set search_path='' as $$
declare invitee uuid; space text; inviter text;
begin
 select id into invitee from auth.users where lower(email)=lower(new.email) limit 1;
 if invitee is null or invitee=new.invited_by then return null; end if;
 select name into space from public.workspaces where id=new.workspace_id;
 select coalesce(nullif(left(raw_user_meta_data->>'full_name',80),''),'A teammate') into inviter
  from auth.users where id=new.invited_by;
 perform aedrova_private.notify_user(invitee,null,'invite:'||new.id,'people.invite',
  'Invitation to '||coalesce(space,'a workspace'),coalesce(inviter,'A teammate')||' invited you.',
  coalesce(inviter,''),jsonb_build_object('view','invites'));
 return null;
end $$;
revoke all on function aedrova_private.notify_invitation() from public,anon,authenticated;
create trigger notify_invitation after insert on public.workspace_invitations
 for each row execute function aedrova_private.notify_invitation();

-- A changed role is a workspace status change for the person whose role changed.
create function aedrova_private.notify_role_change() returns trigger
language plpgsql security definer set search_path='' as $$
declare space text;
begin
 if new.role is not distinct from old.role or new.user_id=auth.uid() then return null; end if;
 select name into space from public.workspaces where id=new.workspace_id;
 perform aedrova_private.notify_user(new.user_id,new.workspace_id,
  'role:'||new.workspace_id||':'||new.role||':'||extract(epoch from now())::bigint,
  'workspace.status','Your role in '||coalesce(space,'this workspace')||' is now '||new.role,
  '','',jsonb_build_object('workspace_id',new.workspace_id));
 return null;
end $$;
revoke all on function aedrova_private.notify_role_change() from public,anon,authenticated;
create trigger notify_role_change after update of role on public.workspace_members
 for each row execute function aedrova_private.notify_role_change();

commit;
