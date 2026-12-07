begin;
insert into auth.users(id,email,email_confirmed_at) values
 ('f7000000-0000-0000-0000-000000000001','bud-report-owner@test.local',now()),
 ('f7000000-0000-0000-0000-000000000002','bud-report-member@test.local',now()),
 ('f7000000-0000-0000-0000-000000000003','bud-report-outsider@test.local',now()),
 ('f7000000-0000-0000-0000-000000000004','bud-report-guest@test.local',now());
create or replace function pg_temp.check_true(ok boolean,description text) returns void language plpgsql as $$
begin if ok is distinct from true then raise exception 'FAIL: %',description; end if; end $$;
create or replace function pg_temp.denied(statement text,code text default '42501') returns void language plpgsql as $$
declare actual text;
begin begin execute statement; exception when others then get stacked diagnostics actual=returned_sqlstate;
 if actual=code then return; end if; raise; end; raise exception 'FAIL: unauthorized action succeeded: %',statement; end $$;
create or replace function pg_temp.post(id text,workspace text,dot text,owner text,body text,avatar text default '{}')
returns text language sql as $$
 select format('select public.post_bud_monitor_report(%L::uuid,%L::uuid,%L::uuid,%L::uuid,%L,%L::jsonb)',
  id,workspace,dot,owner,body,avatar)
$$;
-- Owner sets up a workspace with a Bud; a member and a guest join; an outsider owns another.
set local role authenticated;
set local request.jwt.claim.sub='f7000000-0000-0000-0000-000000000001';
select set_config('test.w',public.onboard_workspace('Bud reports','Aedrova','codex')::text,true);
select set_config('test.b',(public.save_workspace_bud(null,current_setting('test.w')::uuid,0,'github','owner/repo','Ledger')).id::text,true);
select set_config('test.general',(select id::text from public.channels where workspace_id=current_setting('test.w')::uuid and name='general'),true);
select set_config('test.invite',public.create_invitation(current_setting('test.w')::uuid,'bud-report-member@test.local','member'),true);
select set_config('test.guest_invite',public.create_invitation(current_setting('test.w')::uuid,'bud-report-guest@test.local','guest'),true);
-- An ordinary chat reply, shared beside its prompt.
select set_config('test.prompt',gen_random_uuid()::text,true);
select public.send_message(current_setting('test.prompt')::uuid,current_setting('test.general')::uuid,'@Aedrova what changed?');
select set_config('test.answer',gen_random_uuid()::text,true);
select public.save_agent_reply(current_setting('test.answer')::uuid,current_setting('test.w')::uuid,current_setting('test.general')::uuid,null,current_setting('test.prompt')::uuid,'Aedrova','Shared answer','{}','{}');
select public.publish_chat_agent_reply(current_setting('test.answer')::uuid);
select set_config('test.private_answer',gen_random_uuid()::text,true);
select public.save_agent_reply(current_setting('test.private_answer')::uuid,current_setting('test.w')::uuid,current_setting('test.general')::uuid,null,current_setting('test.prompt')::uuid,'Aedrova','Unpublished answer','{}','{}');
set local request.jwt.claim.sub='f7000000-0000-0000-0000-000000000002';
select public.accept_invitation(current_setting('test.invite'));
set local request.jwt.claim.sub='f7000000-0000-0000-0000-000000000004';
select public.accept_invitation(current_setting('test.guest_invite'));
set local request.jwt.claim.sub='f7000000-0000-0000-0000-000000000003';
select set_config('test.w2',public.onboard_workspace('Elsewhere','Aedrova','codex')::text,true);
select set_config('test.b2',(public.save_workspace_bud(null,current_setting('test.w2')::uuid,0,'github','other/repo','Other')).id::text,true);
reset role;
-- A deleted Bud, a prompt-less shared reply that is not a report, and a workspace with no #general.
-- The Free plan allows one Bud, so the capacity trigger is paused for this direct insert.
alter table public.workspace_dots disable trigger workspace_bud_capacity;
with x as (insert into public.workspace_dots(workspace_id,provider,resource,name)
 values(current_setting('test.w')::uuid,'github','owner/old','Retired') returning id)
select set_config('test.b4',(select id::text from x),true);
update public.workspace_dots set deleted_at=now() where id=current_setting('test.b4')::uuid;
alter table public.workspace_dots enable trigger workspace_bud_capacity;
select set_config('test.loose',gen_random_uuid()::text,true);
insert into public.agent_reply_history(id,workspace_id,channel_id,author_id,parent_id,prompt_id,agent_name,body,bud_avatar,source_channels,shared)
 values(current_setting('test.loose')::uuid,current_setting('test.w')::uuid,current_setting('test.general')::uuid,
  'f7000000-0000-0000-0000-000000000001',null,null,'Ledger','Not a report','{}',array[current_setting('test.general')::uuid],true);
update public.channels set name='lobby' where workspace_id=current_setting('test.w2')::uuid and name='general';
-- Only the backend role may post; the visibility check is callable by signed-in users.
select pg_temp.check_true(has_function_privilege('aedrova_website','public.post_bud_monitor_report(uuid,uuid,uuid,uuid,text,jsonb)','execute'),'backend role can post');
select pg_temp.check_true(not has_function_privilege('authenticated','public.post_bud_monitor_report(uuid,uuid,uuid,uuid,text,jsonb)','execute'),'signed-in users cannot post');
select pg_temp.check_true(not has_function_privilege('anon','public.post_bud_monitor_report(uuid,uuid,uuid,uuid,text,jsonb)','execute'),'anonymous users cannot post');
select pg_temp.check_true(has_function_privilege('authenticated','aedrova_private.is_bud_monitor_report(uuid)','execute'),'policy check callable');
select pg_temp.check_true(not has_function_privilege('anon','aedrova_private.is_bud_monitor_report(uuid)','execute'),'anonymous users cannot call the check');
select pg_temp.check_true((select relrowsecurity from pg_class where oid='public.bud_monitor_reports'::regclass),'reports table has RLS');
select pg_temp.check_true((select qual from pg_policies where tablename='agent_reply_history' and policyname='agent_reply_history_read') like '%is_bud_monitor_report%','policy reads monitor reports');
set local role authenticated;
set local request.jwt.claim.sub='f7000000-0000-0000-0000-000000000001';
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f7000000-0000-0000-0000-000000000001','Spoofed'));
select pg_temp.denied($q$select count(*) from public.bud_monitor_reports$q$);
reset role;
set local role anon;
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f7000000-0000-0000-0000-000000000001','Spoofed'));
reset role;
select set_config('test.wakes',(select count(*)::text from realtime.test_events where topic='user:f7000000-0000-0000-0000-000000000002'),true);
-- The backend posts into #general once, as the owner, under the Bud's name.
set local role aedrova_website;
select set_config('test.r',gen_random_uuid()::text,true);
select pg_temp.check_true(public.post_bud_monitor_report(current_setting('test.r')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f7000000-0000-0000-0000-000000000001','  Ledger — Daily update  ','{"appearance":"finance"}')=current_setting('test.r')::uuid,'post returns its id');
select pg_temp.check_true(public.post_bud_monitor_report(current_setting('test.r')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f7000000-0000-0000-0000-000000000001','Ledger — Daily update','{"appearance":"finance"}')=current_setting('test.r')::uuid,'retry is idempotent');
select pg_temp.denied(pg_temp.post(current_setting('test.r'),current_setting('test.w'),current_setting('test.b'),'f7000000-0000-0000-0000-000000000001','A different report'),'23505');
select pg_temp.denied(pg_temp.post(current_setting('test.answer'),current_setting('test.w'),current_setting('test.b'),'f7000000-0000-0000-0000-000000000001','Shared answer'),'23505');
select pg_temp.denied($q$select count(*) from public.bud_monitor_reports$q$);
select pg_temp.denied($q$select count(*) from public.agent_reply_history$q$);
-- Membership, the Bud and #general each have their own refusal.
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f7000000-0000-0000-0000-000000000003','Outsider'),'42501');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f7000000-0000-0000-0000-000000000004','Guest'),'42501');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w2'),current_setting('test.b'),'f7000000-0000-0000-0000-000000000003','Wrong workspace'),'P0002');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b2'),'f7000000-0000-0000-0000-000000000001','Bud elsewhere'),'P0002');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b4'),'f7000000-0000-0000-0000-000000000001','Deleted Bud'),'P0002');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w2'),current_setting('test.b2'),'f7000000-0000-0000-0000-000000000003','No general'),'AB404');
-- Bounds and credentials (credential-looking text is built at runtime).
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f7000000-0000-0000-0000-000000000002','   '),'22023');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f7000000-0000-0000-0000-000000000002',repeat('x',8001)),'22023');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f7000000-0000-0000-0000-000000000002','Use s'||'k_live_'||repeat('a',24)),'22023');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f7000000-0000-0000-0000-000000000002','-----BEGIN RSA '||'PRIVATE KEY-----'),'22023');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f7000000-0000-0000-0000-000000000002','Bad avatar','[1]'),'22023');
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f7000000-0000-0000-0000-000000000002','Big avatar',jsonb_build_object('x',repeat('a',1100))::text),'22023');
select pg_temp.denied($q$select public.post_bud_monitor_report(null,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f7000000-0000-0000-0000-000000000002','No id','{}')$q$,'22023');
select pg_temp.check_true(public.post_bud_monitor_report(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f7000000-0000-0000-0000-000000000002',repeat('x',8000),'{}') is not null,'a member may own an update and 8000 characters fit');
reset role;
-- The stored post: shared, no prompt, the owner as author, the Bud's name, #general only.
select pg_temp.check_true((select shared and prompt_id is null and parent_id is null
 and author_id='f7000000-0000-0000-0000-000000000001' and agent_name='Ledger'
 and body='Ledger — Daily update' and channel_id=current_setting('test.general')::uuid
 and source_channels=array[current_setting('test.general')::uuid]
 and bud_avatar='{"appearance":"finance"}'::jsonb
 from public.agent_reply_history where id=current_setting('test.r')::uuid),'post stored as a shared Bud reply');
select pg_temp.check_true((select dot_id=current_setting('test.b')::uuid from public.bud_monitor_reports where reply_id=current_setting('test.r')::uuid),'report recorded');
select pg_temp.check_true((select count(*) from public.agent_reply_history where agent_name='Ledger' and channel_id=current_setting('test.general')::uuid)=3,'one row per id, nothing for refusals');
select pg_temp.check_true((select count(*) from realtime.test_events where topic='user:f7000000-0000-0000-0000-000000000002')>current_setting('test.wakes')::bigint,'channel peers woken');
-- Channel members read the report; non-members and guests do not; ordinary replies are unchanged.
set local role authenticated;
set local request.jwt.claim.sub='f7000000-0000-0000-0000-000000000002';
select pg_temp.check_true(exists(select 1 from public.agent_reply_history where id=current_setting('test.r')::uuid),'member reads the report');
select pg_temp.check_true(exists(select 1 from public.my_agent_replies where id=current_setting('test.r')::uuid),'member reads the report through the view');
select pg_temp.check_true(exists(select 1 from public.agent_reply_history where id=current_setting('test.answer')::uuid),'member still reads a shared answer beside its prompt');
select pg_temp.check_true(not exists(select 1 from public.agent_reply_history where id=current_setting('test.private_answer')::uuid),'unpublished answer stays private');
select pg_temp.check_true(not exists(select 1 from public.agent_reply_history where id=current_setting('test.loose')::uuid),'prompt-less shared reply that is not a report stays hidden');
set local request.jwt.claim.sub='f7000000-0000-0000-0000-000000000001';
select pg_temp.check_true(exists(select 1 from public.agent_reply_history where id=current_setting('test.loose')::uuid),'author still reads their own replies');
select pg_temp.check_true(exists(select 1 from public.agent_reply_history where id=current_setting('test.r')::uuid),'owner reads the report');
set local request.jwt.claim.sub='f7000000-0000-0000-0000-000000000003';
select pg_temp.check_true(not exists(select 1 from public.agent_reply_history where id=current_setting('test.r')::uuid),'outsider cannot read the report');
set local request.jwt.claim.sub='f7000000-0000-0000-0000-000000000004';
select pg_temp.check_true(not exists(select 1 from public.agent_reply_history where id=current_setting('test.r')::uuid),'guest outside the channel cannot read the report');
-- A message being unsent still hides an ordinary shared answer.
reset role;
update public.messages set unsent_at=now() where id=current_setting('test.prompt')::uuid;
set local role authenticated;
set local request.jwt.claim.sub='f7000000-0000-0000-0000-000000000002';
select pg_temp.check_true(not exists(select 1 from public.agent_reply_history where id=current_setting('test.answer')::uuid),'answer to an unsent prompt is hidden');
select pg_temp.check_true(exists(select 1 from public.agent_reply_history where id=current_setting('test.r')::uuid),'report needs no prompt');
reset role;
-- A private #general is posted to only for an owner who belongs to it.
update public.channels set private=true where id=current_setting('test.general')::uuid;
set local role aedrova_website;
select pg_temp.denied(pg_temp.post(gen_random_uuid()::text,current_setting('test.w'),current_setting('test.b'),'f7000000-0000-0000-0000-000000000002','Private general'),'42501');
reset role;
select pg_temp.check_true(not exists(select 1 from public.agent_reply_history where body='Private general'),'nothing posted into a private #general');
insert into public.channel_members(workspace_id,channel_id,user_id) values(current_setting('test.w')::uuid,current_setting('test.general')::uuid,'f7000000-0000-0000-0000-000000000002');
set local role aedrova_website;
select pg_temp.check_true(public.post_bud_monitor_report(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f7000000-0000-0000-0000-000000000002','Private general','{}') is not null,'a channel member may post into a private #general');
reset role;
rollback;
