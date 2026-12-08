begin;
insert into auth.users(id,email,email_confirmed_at) values
 ('f9000000-0000-0000-0000-000000000001','names-owner@test.local',now());
create or replace function pg_temp.check_true(ok boolean,description text) returns void language plpgsql as $$
begin if ok is distinct from true then raise exception 'FAIL: %',description; end if; end $$;
create or replace function pg_temp.taken(statement text) returns void language plpgsql as $$
declare actual text; said text;
begin
 begin execute statement;
 exception when others then
  get stacked diagnostics actual=returned_sqlstate, said=message_text;
  -- Older, narrower guards answer first with their own words for exact matches.
  if actual='22023' and (said like 'That name is already used%'
   or said like 'Name already belongs%' or said like '%name%') then return; end if;
  raise;
 end;
 raise exception 'FAIL: a shared name was accepted: %',statement;
end $$;
set local role authenticated;
set local request.jwt.claim.sub='f9000000-0000-0000-0000-000000000001';
select set_config('test.w',public.onboard_workspace('Name acceptance','Atlas','codex')::text,true);
select set_config('test.t','{"name":"Pixel","role":"engineering","shape":"round","color":"#4388F5","personality":"concise","reporting":"quiet","effort":"quick","importance":"normal","responsibilities":"Review"}',true);
reset role;
-- Plan limits have their own tests; they are off inside this rolled-back transaction only.
alter table public.workspace_dots disable trigger workspace_bud_capacity;
insert into public.workspace_dots(workspace_id,provider,resource,name,color,shape,created_by)
 values(current_setting('test.w')::uuid,'github','o/one','Ada Lovelace','#4388F5','round','f9000000-0000-0000-0000-000000000001');
insert into public.ai_teammates(id,workspace_id,config,created_by)
 values('f9100000-0000-0000-0000-000000000001',current_setting('test.w')::uuid,current_setting('test.t')::jsonb,'f9000000-0000-0000-0000-000000000001');

-- Bud against Bud, teammate and agent, whatever the capitals or spacing.
select pg_temp.taken($q$insert into public.workspace_dots(workspace_id,provider,resource,name,color,shape,created_by) values(current_setting('test.w')::uuid,'github','o/two','ada   lovelace ','#4388F5','round','f9000000-0000-0000-0000-000000000001')$q$);
select pg_temp.taken($q$insert into public.workspace_dots(workspace_id,provider,resource,name,color,shape,created_by) values(current_setting('test.w')::uuid,'github','o/two','PIXEL','#4388F5','round','f9000000-0000-0000-0000-000000000001')$q$);
select pg_temp.taken($q$insert into public.workspace_dots(workspace_id,provider,resource,name,color,shape,created_by) values(current_setting('test.w')::uuid,'github','o/two','atlas ','#4388F5','round','f9000000-0000-0000-0000-000000000001')$q$);
-- Teammate against Bud.
insert into public.workspace_dots(workspace_id,provider,resource,name,color,shape,created_by)
 values(current_setting('test.w')::uuid,'github','o/three','Orbit','#4388F5','round','f9000000-0000-0000-0000-000000000001');
select pg_temp.taken($q$insert into public.ai_teammates(id,workspace_id,config,created_by) values('f9100000-0000-0000-0000-000000000002',current_setting('test.w')::uuid,jsonb_set(current_setting('test.t')::jsonb,'{name}','"orbit"'),'f9000000-0000-0000-0000-000000000001')$q$);
-- Agent renamed onto a Bud or teammate.
select pg_temp.taken($q$update public.workspace_agent_preferences set nickname='Ada  Lovelace' where workspace_id=current_setting('test.w')::uuid$q$);
select pg_temp.taken($q$update public.workspace_agent_preferences set nickname='pixel' where workspace_id=current_setting('test.w')::uuid$q$);

-- Saving without renaming still works, and a removed Bud frees its name.
update public.workspace_dots set name='Orbit' where resource='o/three';
update public.workspace_agent_preferences set nickname='Atlas' where workspace_id=current_setting('test.w')::uuid;
update public.workspace_dots set deleted_at=now() where resource='o/three';
insert into public.workspace_dots(workspace_id,provider,resource,name,color,shape,created_by)
 values(current_setting('test.w')::uuid,'github','o/four','Orbit','#4388F5','round','f9000000-0000-0000-0000-000000000001');
select pg_temp.taken($q$update public.workspace_dots set deleted_at=null where resource='o/three'$q$);
select pg_temp.check_true((select count(*)=1 from public.workspace_dots where workspace_id=current_setting('test.w')::uuid and deleted_at is null and name='Orbit'),'one live Orbit');
rollback;
