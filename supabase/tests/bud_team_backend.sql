begin;
insert into auth.users(id,email,email_confirmed_at) values
 ('f6100000-0000-0000-0000-000000000001','bud-team-owner@test.local',now()),
 ('f6100000-0000-0000-0000-000000000002','bud-team-outsider@test.local',now());
create or replace function pg_temp.check_true(ok boolean,description text) returns void language plpgsql as $$
begin if ok is distinct from true then raise exception 'FAIL: %',description; end if; end $$;
create or replace function pg_temp.denied(statement text,code text default '42501') returns void language plpgsql as $$
declare actual text;
begin begin execute statement; exception when others then get stacked diagnostics actual=returned_sqlstate;
 if actual=code then return; end if; raise; end; raise exception 'FAIL: unauthorized action succeeded: %',statement; end $$;
-- Owner sets up a workspace with a Bud; an outsider owns a different workspace and Bud.
set local role authenticated;
set local request.jwt.claim.sub='f6100000-0000-0000-0000-000000000001';
select set_config('test.w',public.onboard_workspace('Bud team','Aedrova','codex')::text,true);
select set_config('test.b',(public.save_workspace_bud(null,current_setting('test.w')::uuid,0,'github','owner/repo','Builder')).id::text,true);
set local request.jwt.claim.sub='f6100000-0000-0000-0000-000000000002';
select set_config('test.w2',public.onboard_workspace('Elsewhere','Aedrova','codex')::text,true);
select set_config('test.b2',(public.save_workspace_bud(null,current_setting('test.w2')::uuid,0,'github','other/repo','Other')).id::text,true);
reset role;
-- Two more Buds in the first workspace. The Free plan allows one, so the capacity trigger is
-- paused for these direct inserts only.
alter table public.workspace_dots disable trigger workspace_bud_capacity;
-- The finance Bud's instructions hold credential-looking text built at runtime.
with x as (insert into public.workspace_dots(workspace_id,provider,resource,name,role,instructions)
 values(current_setting('test.w')::uuid,'github','owner/money','Penny','Finance · Watch revenue',
  'Use s'||'k_live_'||repeat('a',24)) returning id)
select set_config('test.b3',(select id::text from x),true);
with x as (insert into public.workspace_dots(workspace_id,provider,resource,name,role)
 values(current_setting('test.w')::uuid,'github','owner/old','Retired','research') returning id)
select set_config('test.b4',(select id::text from x),true);
update public.workspace_dots set deleted_at=now() where id=current_setting('test.b4')::uuid;
alter table public.workspace_dots enable trigger workspace_bud_capacity;
-- Only the backend role may call it.
select pg_temp.check_true(has_function_privilege('aedrova_website','public.bud_team_for_backend(uuid)','execute'),'backend role can call');
select pg_temp.check_true(not has_function_privilege('authenticated','public.bud_team_for_backend(uuid)','execute'),'signed-in users cannot call');
select pg_temp.check_true(not has_function_privilege('anon','public.bud_team_for_backend(uuid)','execute'),'anonymous users cannot call');
set local role authenticated;
set local request.jwt.claim.sub='f6100000-0000-0000-0000-000000000001';
select pg_temp.denied($q$select public.bud_team_for_backend(current_setting('test.w')::uuid)$q$);
reset role;
set local role anon;
select pg_temp.denied($q$select public.bud_team_for_backend(current_setting('test.w')::uuid)$q$);
reset role;
-- The backend sees the workspace's live Buds as id, name and role only.
set local role aedrova_website;
select set_config('test.team',public.bud_team_for_backend(current_setting('test.w')::uuid)::text,true);
select pg_temp.check_true(jsonb_array_length(current_setting('test.team')::jsonb)=2,'two live Buds');
select pg_temp.check_true(current_setting('test.team')::jsonb @> jsonb_build_array(jsonb_build_object('id',current_setting('test.b'),'name','Builder')),'first Bud listed');
select pg_temp.check_true(current_setting('test.team')::jsonb @> jsonb_build_array(jsonb_build_object('id',current_setting('test.b3'),'name','Penny','role','Finance · Watch revenue')),'role returned');
select pg_temp.check_true(not current_setting('test.team')::jsonb @> jsonb_build_array(jsonb_build_object('id',current_setting('test.b4'))),'deleted Bud hidden');
select pg_temp.check_true(not current_setting('test.team')::jsonb @> jsonb_build_array(jsonb_build_object('id',current_setting('test.b2'))),'other workspace hidden');
select pg_temp.check_true((select bool_and((select array_agg(k order by k) from jsonb_object_keys(e) k)=array['id','name','role'])
 from jsonb_array_elements(current_setting('test.team')::jsonb) e),'only safe columns');
select pg_temp.check_true(position('_live_' in current_setting('test.team'))=0,'instructions never returned');
select pg_temp.check_true(public.bud_team_for_backend(gen_random_uuid())='[]'::jsonb,'unknown workspace is empty');
select pg_temp.denied($q$select count(*) from public.workspace_dots$q$);
reset role;
rollback;
