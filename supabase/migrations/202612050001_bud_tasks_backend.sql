begin;

-- The Bud task worker runs on the website backend with no user session. It checks a
-- task's authority and posts the Bud's answer only through these two functions.

create function public.bud_task_authority(p_workspace uuid,p_user uuid,p_dot uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare member_role text; bud jsonb;
begin
 select m.role into member_role from public.workspace_members m
  where m.workspace_id=p_workspace and m.user_id=p_user;
 select jsonb_build_object('id',d.id,'workspace_id',d.workspace_id,'provider',d.provider,
  'resource',d.resource,'name',d.name,'role',d.role,'instructions',d.instructions,
  'color',d.color,'shape',d.shape,'appearance',d.appearance,'version',d.version)
  into bud from public.workspace_dots d
  where d.id=p_dot and d.workspace_id=p_workspace and d.deleted_at is null;
 return jsonb_build_object('role',member_role,'bud',bud);
end $$;

-- Writes the answer into the assigner's private Bud conversation the way the desktop
-- does: an assistant row replying to the question the task was created from.
-- Refusals: 42501 not a member, P0002 Bud unavailable, 22023 invalid reply,
-- 55000 question unavailable, 23505 already answered differently.
create function public.post_bud_task_reply(p_id uuid,p_workspace uuid,p_dot uuid,
 p_user uuid,p_reply_to uuid,p_body text) returns uuid
language plpgsql security definer set search_path='' as $$
declare existing public.bud_messages;
begin
 if coalesce((select m.role from public.workspace_members m
  where m.workspace_id=p_workspace and m.user_id=p_user),'') not in ('owner','admin','member') then
  raise exception 'This person is no longer a member of the workspace' using errcode='42501';
 end if;
 if not exists(select 1 from public.workspace_dots d
  where d.id=p_dot and d.workspace_id=p_workspace and d.deleted_at is null) then
  raise exception 'This Bud is no longer available in this workspace' using errcode='P0002';
 end if;
 if p_id is null or p_reply_to is null or p_body is null
  or length(btrim(p_body)) not between 1 and 8000 then
  raise exception 'Invalid Bud task reply' using errcode='22023';
 end if;
 if p_body ~ '(sb_secret_|sk-(proj-|ant-)|[sr]k_(live|test)_|whsec_|gh[pousr]_)[A-Za-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY-----' then
  raise exception 'Remove credentials before posting a Bud reply' using errcode='22023';
 end if;
 perform pg_advisory_xact_lock(hashtextextended('bud-chat:'||p_user::text,0));
 select * into existing from public.bud_messages where id=p_id;
 if found then
  if existing.user_id<>p_user or existing.bud_id<>p_dot or existing.role<>'assistant'
   or existing.body<>btrim(p_body) or existing.reply_to is distinct from p_reply_to then
   raise exception 'Message identity conflict' using errcode='23505';
  end if;
  return existing.id;
 end if;
 if not exists(select 1 from public.bud_messages q where q.id=p_reply_to
  and q.user_id=p_user and q.bud_id=p_dot and q.role='user') then
  raise exception 'The question for this reply is no longer available' using errcode='55000';
 end if;
 if exists(select 1 from public.bud_messages a where a.reply_to=p_reply_to) then
  raise exception 'This question was already answered' using errcode='23505';
 end if;
 insert into public.bud_messages(id,bud_id,user_id,role,body,reply_to)
  values(p_id,p_dot,p_user,'assistant',btrim(p_body),p_reply_to);
 return p_id;
end $$;

revoke all on function public.bud_task_authority(uuid,uuid,uuid),
 public.post_bud_task_reply(uuid,uuid,uuid,uuid,uuid,text) from public,anon,authenticated;
do $$ begin
 if exists(select 1 from pg_roles where rolname='aedrova_website') then
  grant execute on function public.bud_task_authority(uuid,uuid,uuid),
   public.post_bud_task_reply(uuid,uuid,uuid,uuid,uuid,text) to aedrova_website;
 end if;
end $$;
notify pgrst, 'reload schema';
commit;
