begin;
-- Separate from workspace_dots. No shared prompt or credential is inherited.
create table aedrova_private.personal_buds (
 workspace_id uuid not null,
 user_id uuid not null,
 id uuid unique not null default gen_random_uuid(),
 revision bigint not null default 0,
 settings jsonb not null default '{"name":"Bud","character":"Kip","color":"Jade","instructions":"","capabilities":{}}',
 primary key(workspace_id,user_id),
 foreign key(workspace_id,user_id) references public.workspace_members(workspace_id,user_id)
 on delete cascade
);
alter table aedrova_private.personal_buds enable row level security;
revoke all on aedrova_private.personal_buds from public,anon,authenticated;

create function aedrova_private.create_personal_bud() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 insert into aedrova_private.personal_buds(workspace_id,user_id)
 values(new.workspace_id,new.user_id) on conflict do nothing;
 return new;
end $$;
revoke all on function aedrova_private.create_personal_bud() from public,anon,authenticated;
create trigger personal_bud_join after insert on public.workspace_members
 for each row execute function aedrova_private.create_personal_bud();
insert into aedrova_private.personal_buds(workspace_id,user_id)
 select workspace_id,user_id from public.workspace_members on conflict do nothing;

create function public.personal_bud(p_workspace uuid,p_revision bigint default null,p_settings jsonb default null)
returns jsonb language plpgsql security definer set search_path='' as $$
declare actor uuid:=aedrova_private.require_user(); b aedrova_private.personal_buds; k text; v jsonb;
begin
 select * into b from aedrova_private.personal_buds where workspace_id=p_workspace and user_id=actor for update;
 if not found then raise exception 'Workspace membership required'; end if;
 if p_settings is not null then
  if p_revision is distinct from b.revision then raise exception 'Reopen your Bud to see newer changes.'; end if;
  if not coalesce(jsonb_typeof(p_settings)='object'
   and p_settings-array['name','character','color','instructions','capabilities']='{}'::jsonb
   and jsonb_typeof(p_settings->'name')='string'
   and length(trim(p_settings->>'name')) between 1 and 40
   and (p_settings->>'name') !~ '[[:cntrl:]]'
   and p_settings->>'character' in ('Kip','Nimbus','Lux','Pico','Dash','Milo')
   and p_settings->>'color' in ('Jade','Iris','Mango')
   and jsonb_typeof(p_settings->'instructions')='string'
   and length(p_settings->>'instructions')<=1500
   and jsonb_typeof(p_settings->'capabilities')='object',false)
   then raise exception 'Invalid personal Bud settings'; end if;
  for k,v in select * from jsonb_each(p_settings->'capabilities') loop
   if k not in ('research','engineering','design','marketing','finance','product')
    or jsonb_typeof(v)<>'string' or length(v#>>'{}')>500
    then raise exception 'Invalid capability'; end if;
  end loop;
  update aedrova_private.personal_buds set settings=p_settings,revision=revision+1
   where id=b.id returning * into b;
 end if;
 return jsonb_build_object('id',b.id,'revision',b.revision,'settings',b.settings);
end $$;
revoke all on function public.personal_bud(uuid,bigint,jsonb) from public,anon;
grant execute on function public.personal_bud(uuid,bigint,jsonb) to authenticated;
notify pgrst,'reload schema';
commit;
