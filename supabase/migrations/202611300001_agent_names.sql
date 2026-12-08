-- One shared name list per workspace: the main agent, Buds and AI teammates cannot share a
-- name, ignoring capitals and extra spaces. Names that already clash keep working; the check
-- runs only when a name is created, changed or restored.
begin;

create function aedrova_private.name_key(p_name text) returns text
language sql immutable set search_path='' as $$
 select lower(regexp_replace(btrim(coalesce(p_name,'')),'\s+',' ','g'))
$$;

create function aedrova_private.name_holder(p_workspace uuid,p_name text,p_kind text,p_id uuid)
returns text language sql stable security definer set search_path='' as $$
 select holder from (
  select 'the main agent' as holder from public.workspace_agent_preferences
   where p_kind<>'agent' and workspace_id=p_workspace
    and aedrova_private.name_key(nickname)=aedrova_private.name_key(p_name)
  union all
  select 'a Bud' from public.workspace_dots
   where workspace_id=p_workspace and deleted_at is null and (p_kind<>'bud' or id<>p_id)
    and aedrova_private.name_key(name)=aedrova_private.name_key(p_name)
  union all
  select 'an AI teammate' from public.ai_teammates
   where workspace_id=p_workspace and deleted_at is null and (p_kind<>'teammate' or id<>p_id)
    and aedrova_private.name_key(config->>'name')=aedrova_private.name_key(p_name)
 ) taken limit 1
$$;

create function aedrova_private.guard_shared_name() returns trigger
language plpgsql security definer set search_path='' as $$
declare
 kind text:=tg_argv[0];
 wanted text;
 identity uuid;
 unchanged boolean:=false;
 holder text;
begin
 -- An upsert runs this as an insert even when the row exists, so compare with what is stored.
 if kind='agent' then
  wanted:=new.nickname;
  select exists(select 1 from public.workspace_agent_preferences p where p.workspace_id=new.workspace_id
   and aedrova_private.name_key(p.nickname)=aedrova_private.name_key(wanted)) into unchanged;
 elsif kind='bud' then
  if new.deleted_at is not null then return new; end if;
  wanted:=new.name; identity:=new.id;
  select exists(select 1 from public.workspace_dots d where d.id=new.id and d.deleted_at is null
   and aedrova_private.name_key(d.name)=aedrova_private.name_key(wanted)) into unchanged;
 else
  if new.deleted_at is not null then return new; end if;
  wanted:=new.config->>'name'; identity:=new.id;
  select exists(select 1 from public.ai_teammates t where t.id=new.id and t.deleted_at is null
   and aedrova_private.name_key(t.config->>'name')=aedrova_private.name_key(wanted)) into unchanged;
 end if;
 if unchanged then return new; end if;
 -- Two people saving the same name at once take turns, so the second one sees the first.
 perform pg_advisory_xact_lock(hashtextextended(new.workspace_id::text,73130001));
 holder:=aedrova_private.name_holder(new.workspace_id,wanted,kind,identity);
 if holder is not null then
  raise exception 'That name is already used by % in this workspace',holder using errcode='22023';
 end if;
 return new;
end $$;

revoke all on function aedrova_private.name_key(text),
 aedrova_private.name_holder(uuid,text,text,uuid),
 aedrova_private.guard_shared_name() from public,anon,authenticated;

create trigger shared_agent_name before insert or update of nickname
 on public.workspace_agent_preferences
 for each row execute function aedrova_private.guard_shared_name('agent');
create trigger shared_bud_name before insert or update of name,deleted_at
 on public.workspace_dots
 for each row execute function aedrova_private.guard_shared_name('bud');
create trigger shared_teammate_name before insert or update of config,deleted_at
 on public.ai_teammates
 for each row execute function aedrova_private.guard_shared_name('teammate');
commit;
