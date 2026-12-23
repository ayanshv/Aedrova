-- Keep the deployed checks and grants on personal_work. Only private topic watches
-- can supply a bounded set of untrusted public search results at creation.
begin;
do $migration$
declare
 definition text := pg_get_functiondef('public.personal_work(uuid,uuid,text,jsonb)'::regprocedure);
 original text := $before$insert into aedrova_private.bud_missions(bud_id,workspace,objective,source,minutes,shared,specialist)
   values(p_bud,p_workspace,regexp_replace(trim(content),'[[:space:]]+',' ','g'),
    p_data->>'source',cadence,coalesce((p_data->>'shared')::boolean,false),
    coalesce(p_data->>'specialist','general'))$before$;
 replacement text := $after$insert into aedrova_private.bud_missions(bud_id,workspace,objective,source,minutes,shared,specialist,page_state)
   values(p_bud,p_workspace,regexp_replace(trim(content),'[[:space:]]+',' ','g'),
    p_data->>'source',cadence,coalesce((p_data->>'shared')::boolean,false),
    coalesce(p_data->>'specialist','general'),
    case when p_data->>'source'='Public web' and not coalesce((p_data->>'shared')::boolean,false)
      and jsonb_typeof(p_data->'destinations')='array' and octet_length((p_data->'destinations')::text)<=24000
      then jsonb_build_object('destinations',p_data->'destinations') else '{}'::jsonb end)$after$;
begin
 if strpos(definition,original)=0 then raise exception 'Unexpected personal_work definition'; end if;
 execute replace(definition,original,replacement);
end $migration$;
commit;
