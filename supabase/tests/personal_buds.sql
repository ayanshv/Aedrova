begin;
insert into auth.users(id,email,email_confirmed_at) values
 ('f4000000-0000-0000-0000-000000000001','bud-chat-owner@test.local',now()),
 ('f4000000-0000-0000-0000-000000000002','bud-chat-member@test.local',now()),
 ('f4000000-0000-0000-0000-000000000003','bud-chat-outsider@test.local',now());
create or replace function pg_temp.check_true(ok boolean,description text) returns void language plpgsql as $$
begin if ok is distinct from true then raise exception 'FAIL: %',description; end if; end $$;
create or replace function pg_temp.denied(statement text,code text default '42501') returns void language plpgsql as $$
declare actual text;
begin begin execute statement; exception when others then get stacked diagnostics actual=returned_sqlstate;
 if actual=code then return; end if; raise; end; raise exception 'FAIL: unauthorized action succeeded'; end $$;
set local role authenticated;
set local request.jwt.claim.sub='f4000000-0000-0000-0000-000000000001';
select set_config('test.w',public.onboard_workspace('Private Bud chat','Aedrova','codex')::text,true);
select set_config('test.b',public.personal_bud(current_setting('test.w')::uuid)->>'id',true);

do $$
declare w uuid:=current_setting('test.w')::uuid; b uuid:=current_setting('test.b')::uuid;
 profile jsonb:=public.personal_bud(w); message jsonb:=jsonb_build_object('p_id',gen_random_uuid(),'p_body','private','specialist','product');
begin
 perform public.personal_bud(w,0,profile->'settings'||'{"name":"Sprout","capabilities":{"research":"pricing"}}');
 perform pg_temp.check_true(public.personal_bud(w)->'settings'->>'name'='Sprout','saved');
 perform public.personal_work(w,b,'append',message);
 perform public.personal_work(w,b,'append',message);
 perform pg_temp.check_true(public.personal_work(w,b,'history')->0->>'specialist'='product','turn focus');
 perform public.personal_work(w,b,'outcome',jsonb_build_object('p_id',gen_random_uuid(),'p_body','Completed'));
 perform pg_temp.check_true(jsonb_array_length(public.personal_work(w,b,'history'))=1,'retry');
 perform public.personal_work(w,b,'create','{"p_body":"test","source":"Hacker News","hours":24,"shared":true}');
 perform public.personal_work(w,b,'create','{"p_body":"private","source":"Hacker News","hours":24}');
end $$;
select pg_temp.denied('select public.personal_mission_tick(gen_random_uuid())');
select pg_temp.denied('select public.accept_bud_dispatch(gen_random_uuid())');
select pg_temp.denied('select * from aedrova_private.bud_mail');
select set_config('test.invite',public.create_invitation(current_setting('test.w')::uuid,'bud-chat-member@test.local','member'),true);
set local request.jwt.claim.sub='f4000000-0000-0000-0000-000000000002';
select public.accept_invitation(current_setting('test.invite'));
select pg_temp.denied('select public.personal_work(current_setting(''test.w'')::uuid,current_setting(''test.b'')::uuid,''history'')');
do $$
declare w uuid:=current_setting('test.w')::uuid; b uuid:=(public.personal_bud(w)->>'id')::uuid;
begin
 perform pg_temp.check_true(public.personal_work(w,b,'history')='[]','private');
 begin
  perform public.personal_work(w,b,'create','{"p_body":"blocked","source":"Hacker News","hours":24}');
  raise exception 'Missing research accepted';
 exception when insufficient_privilege then null; end;
 perform public.personal_bud(w,0,public.personal_bud(w)->'settings'||'{"capabilities":{"research":""}}');

 perform pg_temp.check_true(public.personal_work(w,b,'activity')->'events'='[]','private outcome');
 begin
  perform public.personal_work(w,b,'create','{"p_body":"TEST","source":"Hacker News","hours":24,"shared":true}');
  raise exception 'duplicate accepted';
 exception when raise_exception then
  if sqlerrm<>'This mission already exists' then raise; end if;
 end;
 perform pg_temp.check_true(jsonb_array_length(public.personal_work(w,b,'activity')->'missions')=1,'only shared');
end $$;
reset role;
do $$
declare l uuid:=gen_random_uuid(); task jsonb;
begin
 task:=public.personal_mission_tick(l);
 perform pg_temp.check_true(task is not null,'claim');
 perform pg_temp.check_true(task->>'specialist'='general' and task->>'method_version'='1','worker method');
 perform pg_temp.check_true(public.personal_mission_tick(l,'{"fingerprint":"one","body":"abc"}')='true','first report');
 perform pg_temp.check_true(public.personal_mission_tick(l,'{"fingerprint":"one","body":"abc"}') is null,'expired lease');
 perform pg_temp.check_true((select count(*)=1 from public.user_notifications
  where key='personal-mission:'||l),'exactly one alert');
 update aedrova_private.bud_missions set due=now()-interval '1 minute'
  where fingerprint='one';
 l:=gen_random_uuid();
 perform public.personal_mission_tick(l);
 perform pg_temp.check_true(public.personal_mission_tick(l,'{"fingerprint":"one","body":"abc"}')='false','unchanged');
 perform pg_temp.check_true(not exists(select from public.user_notifications
  where key='personal-mission:'||l),'no repeat alert');
end $$;
set local role authenticated;
set local request.jwt.claim.sub='f4000000-0000-0000-0000-000000000001';
do $$
declare w uuid:=current_setting('test.w')::uuid; b uuid:=current_setting('test.b')::uuid;
 m jsonb; args jsonb;
begin
 for m in select * from jsonb_array_elements(public.personal_work(w,b,'activity')->'missions') loop
  args:=jsonb_build_object('p_id',m->>'id');
  perform public.personal_work(w,b,'pause',args);
  perform public.personal_work(w,b,'resume',args);
  perform public.personal_work(w,b,'cancel',args);
 end loop;
 perform pg_temp.check_true(public.personal_work(w,b,'activity')->'missions'='[]','owner cancel');
end $$;
select set_config('test.job',public.personal_work(current_setting('test.w')::uuid,current_setting('test.b')::uuid,
 'create','{"p_body":"robotics","specialist":"engineering","source":"Cross-source","hours":24,"shared":true}')->'missions'->0->>'id',true);
select public.personal_work(current_setting('test.w')::uuid,current_setting('test.b')::uuid,'delegate',
 jsonb_build_object('p_id',current_setting('test.job'),'recipient','f4000000-0000-0000-0000-000000000002'));
select pg_temp.denied($q$select public.personal_work(current_setting('test.w')::uuid,current_setting('test.b')::uuid,
 'accept',jsonb_build_object('p_id',current_setting('test.job')))$q$);
set local request.jwt.claim.sub='f4000000-0000-0000-0000-000000000002';
do $$
declare w uuid:=current_setting('test.w')::uuid; b uuid:=(public.personal_bud(w)->>'id')::uuid;
 args jsonb:=jsonb_build_object('p_id',current_setting('test.job')); result jsonb;
begin
 perform pg_temp.check_true(public.personal_work(w,b,'activity')->'missions'->0->>'offered'='true','recipient');
 begin
  perform public.personal_work(w,b,'specialize',args||'{"specialist":"designer"}');
  raise exception 'Non-owner edited mission';
 exception when insufficient_privilege then null; end;
 begin
  perform public.personal_work(w,b,'reschedule',args||'{"minutes":5}');
  raise exception 'Non-owner changed frequency';
 exception when insufficient_privilege then null; end;
 result:=public.personal_work(w,b,'accept',args);
 result:=public.personal_work(w,b,'reschedule',args||'{"minutes":5}');
 perform pg_temp.check_true(result->'missions'->0->>'minutes'='5','rapid checks');
 begin
  perform public.personal_work(w,b,'reschedule',args||'{"minutes":1}');
  raise exception 'Unbounded frequency';
 exception when check_violation then null; end;
 perform pg_temp.check_true(result->'missions'->0->>'specialist'='engineering','mode retained');
 result:=public.personal_work(w,b,'specialize',args||'{"specialist":"designer"}');
 perform pg_temp.check_true(result->'missions'->0->>'specialist'='designer','mode changed');
 perform pg_temp.check_true(result->'missions'->0->>'id'=current_setting('test.job'),'same mission');
 perform pg_temp.check_true(result->'missions'->0->>'mine'='true','transfer');
 perform pg_temp.check_true(jsonb_array_length(result->'missions')=1,'no duplicate worker');
 perform public.personal_work(w,b,'pause',args);
end $$;
set local request.jwt.claim.sub='f4000000-0000-0000-0000-000000000001';
select pg_temp.denied($q$select public.personal_work(current_setting('test.w')::uuid,current_setting('test.b')::uuid,
 'resume',jsonb_build_object('p_id',current_setting('test.job')))$q$);
select public.personal_work(current_setting('test.w')::uuid,current_setting('test.b')::uuid,
 'create','{"p_body":"https://example.com/pricing","source":"Public page","minutes":5}');
reset role;
do $$
declare l uuid:=gen_random_uuid(); task jsonb;
begin
 task:=public.personal_mission_tick(l);
 perform pg_temp.check_true(task->>'source'='Public page','public page claimed');
 perform public.personal_mission_tick(l,'{"fingerprint":"v1","body":"pricing","page_state":{"test":1},"checked":1,"elapsed_ms":450}');
 perform pg_temp.check_true(exists(select from aedrova_private.bud_missions
  where source='Public page' and due=last_started+interval '5 minutes' and checks=1 and elapsed_ms=450),'five minute cadence');
 update aedrova_private.bud_missions set due=now() where source='Public page';
 l:=gen_random_uuid();
 task:=public.personal_mission_tick(l);
 perform pg_temp.check_true(task->'page_state'='{"test":1}','worker history');
 perform public.personal_mission_tick(l,'{}');
 perform pg_temp.check_true(exists(select from aedrova_private.bud_missions
  where source='Public page' and fingerprint='v1' and page_state='{"test":1}' and checks=2
   and unavailable=1 and failures=1 and checked=0),'retain evidence on failed fetch');
end $$;
do $$
declare t uuid;
begin
 insert into aedrova_private.watch_dispatch default values returning ticket into t;
 perform pg_temp.check_true(public.accept_bud_dispatch(t),'valid dispatch');
 perform pg_temp.check_true(not public.accept_bud_dispatch(t),'dispatch replay rejected');
 insert into aedrova_private.watch_dispatch(created_at) values(now()-interval '10 minutes') returning ticket into t;
 perform pg_temp.check_true(not public.accept_bud_dispatch(t),'expired dispatch rejected');
end $$;
set local role authenticated;
select public.personal_work(current_setting('test.w')::uuid,current_setting('test.b')::uuid,
 'create','{"p_body":"funding","source":"Public web","minutes":5,"destinations":[["Fund","https://example.com/apply"]]}');
select public.personal_work(current_setting('test.w')::uuid,current_setting('test.b')::uuid,
 'create','{"p_body":"shared funding","source":"Public web","shared":true,"minutes":5,"destinations":[["Fund","https://example.com/apply"]]}');
reset role;
select pg_temp.check_true(exists(select from aedrova_private.bud_missions where objective='funding'
 and page_state->'destinations'->0->>1='https://example.com/apply'),'save private destinations');
select pg_temp.check_true(exists(select from aedrova_private.bud_missions where objective='shared funding'
 and page_state='{}'),'exclude private destinations from shared watches');
rollback;
