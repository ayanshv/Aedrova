begin;

-- The Bud task worker reads which Buds a workspace has so a Bud can hand a task to the
-- teammate that fits it best. Returns only id, name and role; never instructions or
-- connection details.

create function public.bud_team_for_backend(p_workspace uuid)
returns jsonb language sql stable security definer set search_path='' as $$
 select coalesce(jsonb_agg(jsonb_build_object('id',d.id,'name',d.name,'role',d.role)
  order by d.created_at,d.id),'[]'::jsonb)
 from public.workspace_dots d
 where d.workspace_id=p_workspace and d.deleted_at is null;
$$;

revoke all on function public.bud_team_for_backend(uuid) from public,anon,authenticated;
do $$ begin
 if exists(select 1 from pg_roles where rolname='aedrova_website') then
  grant execute on function public.bud_team_for_backend(uuid) to aedrova_website;
 end if;
end $$;
notify pgrst, 'reload schema';
commit;
