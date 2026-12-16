begin;
insert into auth.users(id,email,email_confirmed_at) values
 ('f8000000-0000-0000-0000-000000000001','chan-owner@test.local',now()),
 ('f8000000-0000-0000-0000-000000000002','chan-member@test.local',now()),
 ('f8000000-0000-0000-0000-000000000003','chan-outsider@test.local',now()),
 ('f8000000-0000-0000-0000-000000000004','chan-guest@test.local',now()),
 ('f8000000-0000-0000-0000-000000000005','chan-admin@test.local',now());
create or replace function pg_temp.check_true(ok boolean,description text) returns void language plpgsql as $$
begin if ok is distinct from true then raise exception 'FAIL: %',description; end if; end $$;
create or replace function pg_temp.denied(statement text,code text default '42501') returns void language plpgsql as $$
declare actual text;
begin begin execute statement; exception when others then get stacked diagnostics actual=returned_sqlstate;
 if actual=code then return; end if; raise; end; raise exception 'FAIL: unauthorized action succeeded: %',statement; end $$;
create or replace function pg_temp.post(id text,workspace text,dot text,usr text,prompt text,body text,
 avatar text default '{}',cards text default '[]') returns text language sql as $$
 select format('select public.post_bud_channel_reply(%L::uuid,%L::uuid,%L::uuid,%L::uuid,%L::uuid,%L,%L::jsonb,%L::jsonb)',
  id,workspace,dot,usr,prompt,body,avatar,cards)
$$;
create or replace function pg_temp.setstate(task text,workspace text,dot text,usr text,prompt text,state text)
returns text language sql as $$
 select format('select public.set_bud_channel_task(%L::uuid,%L::uuid,%L::uuid,%L::uuid,%L::uuid,%L)',
  task,workspace,dot,usr,prompt,state)
$$;
set local role authenticated;
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000001';
select set_config('test.w',public.onboard_workspace('Channel tasks','Aedrova','codex')::text,true);
select set_config('test.b',(public.save_workspace_bud(null,current_setting('test.w')::uuid,0,'github','owner/repo','Pebble')).id::text,true);
select set_config('test.general',(select id::text from public.channels where workspace_id=current_setting('test.w')::uuid and name='general'),true);
select set_config('test.secret',public.create_channel(current_setting('test.w')::uuid,'secret',true)::text,true);
select set_config('test.i_member',public.create_invitation(current_setting('test.w')::uuid,'chan-member@test.local','member'),true);
select set_config('test.i_admin',public.create_invitation(current_setting('test.w')::uuid,'chan-admin@test.local','admin'),true);
select set_config('test.i_guest',public.create_invitation(current_setting('test.w')::uuid,'chan-guest@test.local','guest'),true);
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000002';
select public.accept_invitation(current_setting('test.i_member'));
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000005';
select public.accept_invitation(current_setting('test.i_admin'));
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000004';
select public.accept_invitation(current_setting('test.i_guest'));
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000003';
select set_config('test.w2',public.onboard_workspace('Elsewhere','Aedrova','codex')::text,true);
select set_config('test.b2',(public.save_workspace_bud(null,current_setting('test.w2')::uuid,0,'github','other/repo','Other')).id::text,true);
reset role;
insert into public.channel_members(workspace_id,channel_id,user_id) values
 (current_setting('test.w')::uuid,current_setting('test.secret')::uuid,'f8000000-0000-0000-0000-000000000002');
-- The member asks in #general, in a thread of #general, and in the secret channel.
set local role authenticated;
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000002';
select set_config('test.p1',gen_random_uuid()::text,true);
select public.send_message(current_setting('test.p1')::uuid,current_setting('test.general')::uuid,'@Pebble make a doc');
select set_config('test.p2',gen_random_uuid()::text,true);
select public.send_message(current_setting('test.p2')::uuid,current_setting('test.general')::uuid,'@Pebble in a thread',current_setting('test.p1')::uuid);
select set_config('test.p3',gen_random_uuid()::text,true);
select public.send_message(current_setting('test.p3')::uuid,current_setting('test.secret')::uuid,'@Pebble secret work');
select set_config('test.p4',gen_random_uuid()::text,true);
select public.send_message(current_setting('test.p4')::uuid,current_setting('test.general')::uuid,'@Pebble to be unsent');
reset role;
alter table public.workspace_dots disable trigger workspace_bud_capacity;
with x as (insert into public.workspace_dots(workspace_id,provider,resource,name)
 values(current_setting('test.w')::uuid,'github','owner/old','Retired') returning id)
select set_config('test.b4',(select id::text from x),true);
update public.workspace_dots set deleted_at=now() where id=current_setting('test.b4')::uuid;
alter table public.workspace_dots enable trigger workspace_bud_capacity;
-- Privileges: only the backend role.
select pg_temp.check_true(has_function_privilege('aedrova_website','public.bud_channel_access(uuid,uuid,uuid)','execute'),'backend can read access');
select pg_temp.check_true(has_function_privilege('aedrova_website','public.set_bud_channel_task(uuid,uuid,uuid,uuid,uuid,text)','execute'),'backend can set state');
select pg_temp.check_true(has_function_privilege('aedrova_website','public.post_bud_channel_reply(uuid,uuid,uuid,uuid,uuid,text,jsonb,jsonb)','execute'),'backend can post');
select pg_temp.check_true(not has_function_privilege('authenticated','public.bud_channel_access(uuid,uuid,uuid)','execute'),'signed-in users cannot read access');
select pg_temp.check_true(not has_function_privilege('authenticated','public.set_bud_channel_task(uuid,uuid,uuid,uuid,uuid,text)','execute'),'signed-in users cannot set state');
select pg_temp.check_true(not has_function_privilege('authenticated','public.post_bud_channel_reply(uuid,uuid,uuid,uuid,uuid,text,jsonb,jsonb)','execute'),'signed-in users cannot post');
select pg_temp.check_true(not has_function_privilege('anon','public.post_bud_channel_reply(uuid,uuid,uuid,uuid,uuid,text,jsonb,jsonb)','execute'),'anonymous users cannot post');
select pg_temp.check_true((select relrowsecurity from pg_class where oid='public.bud_channel_tasks'::regclass),'table has RLS');
set local role aedrova_website;
-- Access report.
select pg_temp.check_true((public.bud_channel_access(current_setting('test.w')::uuid,'f8000000-0000-0000-0000-000000000002',current_setting('test.p1')::uuid)
 ->>'sender')='f8000000-0000-0000-0000-000000000002','access names the sender');
select pg_temp.check_true((public.bud_channel_access(current_setting('test.w')::uuid,'f8000000-0000-0000-0000-000000000002',current_setting('test.p1')::uuid)
 ->>'channel')=current_setting('test.general'),'access names the channel');
select pg_temp.check_true((public.bud_channel_access(current_setting('test.w')::uuid,'f8000000-0000-0000-0000-000000000002',current_setting('test.p2')::uuid)
 ->>'thread')=current_setting('test.p1'),'access names the thread');
select pg_temp.check_true((public.bud_channel_access(current_setting('test.w')::uuid,'f8000000-0000-0000-0000-000000000002',current_setting('test.p1')::uuid)
 ->>'readable')='true','member can read #general');
select pg_temp.check_true((public.bud_channel_access(current_setting('test.w')::uuid,'f8000000-0000-0000-0000-000000000005',current_setting('test.p3')::uuid)
 ->>'readable')='false','admin outside the secret channel cannot read it');
select pg_temp.check_true((public.bud_channel_access(current_setting('test.w')::uuid,'f8000000-0000-0000-0000-000000000004',current_setting('test.p1')::uuid)
 ->>'readable')='false','guest cannot read #general');
select pg_temp.check_true((public.bud_channel_access(current_setting('test.w')::uuid,'f8000000-0000-0000-0000-000000000003',current_setting('test.p1')::uuid)
 ->>'readable')='false','outsider cannot read');
select pg_temp.check_true(public.bud_channel_access(current_setting('test.w2')::uuid,'f8000000-0000-0000-0000-000000000003',current_setting('test.p1')::uuid) is null,'message in another workspace is not found');
select pg_temp.check_true(public.bud_channel_access(current_setting('test.w')::uuid,'f8000000-0000-0000-0000-000000000002',gen_random_uuid()) is null,'unknown message is not found');
reset role;
select set_config('test.wakes',(select count(*)::text from realtime.test_events where topic='user:f8000000-0000-0000-0000-000000000001'),true);
-- State publishing.
set local role aedrova_website;
select set_config('test.t1',gen_random_uuid()::text,true);
select set_config('test.t3',gen_random_uuid()::text,true);
select set_config('test.t4',gen_random_uuid()::text,true);
select public.set_bud_channel_task(current_setting('test.t1')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f8000000-0000-0000-0000-000000000002',current_setting('test.p1')::uuid,'queued');
select public.set_bud_channel_task(current_setting('test.t1')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f8000000-0000-0000-0000-000000000002',current_setting('test.p1')::uuid,'working');
select public.set_bud_channel_task(current_setting('test.t3')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f8000000-0000-0000-0000-000000000002',current_setting('test.p3')::uuid,'working');
select public.set_bud_channel_task(current_setting('test.t4')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f8000000-0000-0000-0000-000000000002',current_setting('test.p4')::uuid,'queued');
select pg_temp.denied(pg_temp.setstate(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000002',current_setting('test.p1'),'sleeping'),'22023');
select pg_temp.denied(pg_temp.setstate(current_setting('test.t1'),current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000002',current_setting('test.p2'),'working'),'23505');
select pg_temp.denied(pg_temp.setstate(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000003',current_setting('test.p1'),'queued'),'42501');
select pg_temp.denied(pg_temp.setstate(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b4'),'f8000000-0000-0000-0000-000000000002',current_setting('test.p1'),'queued'),'P0002');
select pg_temp.denied(pg_temp.setstate(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000002',gen_random_uuid()::text,'queued'),'P0002');
select pg_temp.denied($q$select count(*) from public.bud_channel_tasks$q$);
reset role;
select pg_temp.check_true((select state from public.bud_channel_tasks where task_id=current_setting('test.t1')::uuid)='working','state updated in place');
select pg_temp.check_true((select count(*) from public.bud_channel_tasks where task_id=current_setting('test.t1')::uuid)=1,'one row per task');
select pg_temp.check_true((select parent_id from public.bud_channel_tasks where task_id=current_setting('test.t1')::uuid) is null,'top-level mention has no thread');
select pg_temp.check_true((select count(*) from realtime.test_events where topic='user:f8000000-0000-0000-0000-000000000001')>current_setting('test.wakes')::bigint,'channel readers woken');
-- Who reads the line.
set local role authenticated;
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000001';
select pg_temp.check_true(exists(select 1 from public.bud_channel_tasks where task_id=current_setting('test.t1')::uuid),'owner reads a #general task line');
select pg_temp.check_true(exists(select 1 from public.bud_channel_tasks where task_id=current_setting('test.t3')::uuid),'owner created the secret channel and reads its line');
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000002';
select pg_temp.check_true(exists(select 1 from public.bud_channel_tasks where task_id=current_setting('test.t1')::uuid),'asker reads the line');
select pg_temp.check_true(exists(select 1 from public.bud_channel_tasks where task_id=current_setting('test.t3')::uuid),'asker reads the secret channel line');
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000005';
select pg_temp.check_true(exists(select 1 from public.bud_channel_tasks where task_id=current_setting('test.t1')::uuid),'admin reads a #general line');
select pg_temp.check_true(not exists(select 1 from public.bud_channel_tasks where task_id=current_setting('test.t3')::uuid),'admin outside the secret channel cannot see its line');
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000004';
select pg_temp.check_true(not exists(select 1 from public.bud_channel_tasks),'guest reads no lines');
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000003';
select pg_temp.check_true(not exists(select 1 from public.bud_channel_tasks),'outsider reads no lines');
reset role;
update public.messages set unsent_at=now() where id=current_setting('test.p4')::uuid;
set local role authenticated;
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000002';
select pg_temp.check_true(not exists(select 1 from public.bud_channel_tasks where task_id=current_setting('test.t4')::uuid),'no line once the mention is unsent');
reset role;
-- Posting the answer.
set local role aedrova_website;
select set_config('test.r',gen_random_uuid()::text,true);
select pg_temp.check_true(public.post_bud_channel_reply(current_setting('test.r')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f8000000-0000-0000-0000-000000000002',current_setting('test.p1')::uuid,'  Made it.  ','{"appearance":"finance"}',
 '[{"app":"docs","kind":"new","title":"Hello","url":"https://docs.google.com/document/d/abc/edit","file_id":"abc"}]')=current_setting('test.r')::uuid,'post returns its id');
select pg_temp.check_true(public.post_bud_channel_reply(current_setting('test.r')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f8000000-0000-0000-0000-000000000002',current_setting('test.p1')::uuid,'Made it.','{"appearance":"finance"}',
 '[{"app":"docs","kind":"new","title":"Hello","url":"https://docs.google.com/document/d/abc/edit","file_id":"abc"}]')=current_setting('test.r')::uuid,'retry is idempotent');
select pg_temp.denied(pg_temp.post(current_setting('test.r'),current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000002',current_setting('test.p1'),'A different answer'),'23505');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000003',current_setting('test.p1'),'Outsider'),'42501');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000004',current_setting('test.p1'),'Guest'),'42501');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000005',current_setting('test.p3'),'Admin outside the channel'),'42501');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b4'),'f8000000-0000-0000-0000-000000000002',current_setting('test.p1'),'Deleted Bud'),'P0002');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b2'),'f8000000-0000-0000-0000-000000000002',current_setting('test.p1'),'Bud elsewhere'),'P0002');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000002',gen_random_uuid()::text,'No such mention'),'P0002');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000002',current_setting('test.p4'),'Mention was unsent'),'55000');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000002',current_setting('test.p1'),'   '),'22023');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000002',current_setting('test.p1'),repeat('x',8001)),'22023');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000002',current_setting('test.p1'),'Use s'||'k_live_'||repeat('a',24)),'22023');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000002',current_setting('test.p1'),'Bad avatar','[1]'),'22023');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000002',current_setting('test.p1'),'Five cards','{}',
 (select jsonb_agg(jsonb_build_object('app','docs','kind','new','title','T','url','https://docs.google.com/document/d/'||i||'/edit','file_id',i::text))::text from generate_series(1,5) i)),'22023');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000002',current_setting('test.p1'),'Elsewhere card','{}',
 '[{"app":"docs","kind":"new","title":"T","url":"https://evil.example/document/d/abc/edit","file_id":"abc"}]'),'22023');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f8000000-0000-0000-0000-000000000002',current_setting('test.p1'),'Not a list','{}','{"a":1}'),'22023');
select set_config('test.r2',gen_random_uuid()::text,true);
select pg_temp.check_true(public.post_bud_channel_reply(current_setting('test.r2')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f8000000-0000-0000-0000-000000000002',current_setting('test.p2')::uuid,'Thread answer','{}','[]')=current_setting('test.r2')::uuid,'thread answer posts');
select set_config('test.r3',gen_random_uuid()::text,true);
select pg_temp.check_true(public.post_bud_channel_reply(current_setting('test.r3')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f8000000-0000-0000-0000-000000000002',current_setting('test.p3')::uuid,'Secret answer','{}','[]')=current_setting('test.r3')::uuid,'secret channel answer posts');
reset role;
select pg_temp.check_true((select shared and prompt_id=current_setting('test.p1')::uuid and parent_id is null
 and author_id='f8000000-0000-0000-0000-000000000002' and agent_name='Pebble' and body='Made it.'
 and channel_id=current_setting('test.general')::uuid and source_channels=array[current_setting('test.general')::uuid]
 and bud_avatar='{"appearance":"finance"}'::jsonb and jsonb_array_length(cards)=1
 from public.agent_reply_history where id=current_setting('test.r')::uuid),'stored beside the mention');
select pg_temp.check_true((select parent_id=current_setting('test.p1')::uuid from public.agent_reply_history where id=current_setting('test.r2')::uuid),'thread answer stays in its thread');
select pg_temp.check_true((select count(*) from public.agent_reply_history where agent_name='Pebble')=3,'one row per id, nothing for refusals');
-- Who reads the answer.
set local role authenticated;
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000001';
select pg_temp.check_true(exists(select 1 from public.agent_reply_history where id=current_setting('test.r')::uuid),'owner reads the answer');
select pg_temp.check_true(exists(select 1 from public.my_agent_replies where id=current_setting('test.r')::uuid and jsonb_array_length(cards)=1),'owner reads its cards through the view');
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000005';
select pg_temp.check_true(exists(select 1 from public.my_agent_replies where id=current_setting('test.r')::uuid),'admin reads a #general answer');
select pg_temp.check_true(not exists(select 1 from public.my_agent_replies where id=current_setting('test.r3')::uuid),'admin outside the secret channel cannot read its answer');
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000004';
select pg_temp.check_true(not exists(select 1 from public.my_agent_replies where id=current_setting('test.r')::uuid),'guest cannot read the answer');
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000003';
select pg_temp.check_true(not exists(select 1 from public.my_agent_replies where id=current_setting('test.r')::uuid),'outsider cannot read the answer');
reset role;
-- Unsending the mention hides its answer and its line.
update public.messages set unsent_at=now() where id=current_setting('test.p1')::uuid;
set local role authenticated;
set local request.jwt.claim.sub='f8000000-0000-0000-0000-000000000001';
select pg_temp.check_true(not exists(select 1 from public.agent_reply_history where id=current_setting('test.r')::uuid),'answer hidden once the mention is unsent');
select pg_temp.check_true(not exists(select 1 from public.bud_channel_tasks where task_id=current_setting('test.t1')::uuid),'line hidden once the mention is unsent');
reset role;
rollback;
