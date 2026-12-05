begin;
insert into auth.users(id,email,email_confirmed_at) values
 ('f6000000-0000-0000-0000-000000000001','bud-task-owner@test.local',now()),
 ('f6000000-0000-0000-0000-000000000002','bud-task-member@test.local',now()),
 ('f6000000-0000-0000-0000-000000000003','bud-task-outsider@test.local',now());
create or replace function pg_temp.check_true(ok boolean,description text) returns void language plpgsql as $$
begin if ok is distinct from true then raise exception 'FAIL: %',description; end if; end $$;
create or replace function pg_temp.denied(statement text,code text default '42501') returns void language plpgsql as $$
declare actual text;
begin begin execute statement; exception when others then get stacked diagnostics actual=returned_sqlstate;
 if actual=code then return; end if; raise; end; raise exception 'FAIL: unauthorized action succeeded: %',statement; end $$;
-- Owner sets up a workspace with a Bud and asks it a private question.
set local role authenticated;
set local request.jwt.claim.sub='f6000000-0000-0000-0000-000000000001';
select set_config('test.w',public.onboard_workspace('Bud tasks','Aedrova','codex')::text,true);
select set_config('test.b',(public.save_workspace_bud(null,current_setting('test.w')::uuid,0,'github','owner/repo','Builder')).id::text,true);
select set_config('test.q',gen_random_uuid()::text,true);
select public.append_bud_message(current_setting('test.q')::uuid,current_setting('test.b')::uuid,'Review the open pull requests');
select set_config('test.invite',public.create_invitation(current_setting('test.w')::uuid,'bud-task-member@test.local','member'),true);
set local request.jwt.claim.sub='f6000000-0000-0000-0000-000000000002';
select public.accept_invitation(current_setting('test.invite'));
select set_config('test.mq',gen_random_uuid()::text,true);
select public.append_bud_message(current_setting('test.mq')::uuid,current_setting('test.b')::uuid,'Member question');
-- An outsider owns a different workspace and Bud.
set local request.jwt.claim.sub='f6000000-0000-0000-0000-000000000003';
select set_config('test.w2',public.onboard_workspace('Elsewhere','Aedrova','codex')::text,true);
select set_config('test.b2',(public.save_workspace_bud(null,current_setting('test.w2')::uuid,0,'github','other/repo','Other')).id::text,true);
-- Signed-in users cannot call the backend functions, even for themselves.
set local request.jwt.claim.sub='f6000000-0000-0000-0000-000000000001';
select pg_temp.denied($q$select public.bud_task_authority(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.b')::uuid)$q$);
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001','spoofed')$q$);
reset role;
set local role anon;
select pg_temp.denied($q$select public.bud_task_authority(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.b')::uuid)$q$);
reset role;
-- The backend role reads authority but has no direct table access.
set local role aedrova_website;
select pg_temp.check_true((select public.bud_task_authority(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.b')::uuid)->>'role')='owner','owner role');
select pg_temp.check_true((select public.bud_task_authority(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000002',current_setting('test.b')::uuid)->>'role')='member','member role');
select pg_temp.check_true((select public.bud_task_authority(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.b')::uuid)->'bud'->>'name')='Builder','Bud row returned');
select pg_temp.check_true((select public.bud_task_authority(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.b')::uuid)->'bud'->>'workspace_id')=current_setting('test.w'),'Bud belongs to workspace');
select pg_temp.check_true((select (public.bud_task_authority(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.b')::uuid)->'bud') ?| array['created_by','deleted_at']) is false,'Bud row is limited to safe columns');
select pg_temp.check_true((select jsonb_typeof(public.bud_task_authority(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000003',current_setting('test.b')::uuid)->'role'))='null','outsider has no role');
select pg_temp.check_true((select jsonb_typeof(public.bud_task_authority(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.b2')::uuid)->'bud'))='null','Bud from another workspace is hidden');
select pg_temp.denied($q$select count(*) from public.bud_messages$q$);
select pg_temp.denied($q$select count(*) from public.workspace_dots$q$);
-- The reply lands in the assigner's private conversation, answering their open question, once.
select set_config('test.r',gen_random_uuid()::text,true);
select pg_temp.check_true(public.post_bud_task_reply(current_setting('test.r')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001','Two pull requests need review.')=current_setting('test.r')::uuid,'reply returns its id');
select pg_temp.check_true(public.post_bud_task_reply(current_setting('test.r')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001','Two pull requests need review.')=current_setting('test.r')::uuid,'retry is idempotent');
select pg_temp.denied($q$select public.post_bud_task_reply(current_setting('test.r')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001','Changed answer')$q$);
select pg_temp.denied($q$select public.post_bud_task_reply(current_setting('test.r')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002','Two pull requests need review.')$q$);
-- Bounds, credentials and identity checks.
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002','   ')$q$,'22023');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002',repeat('x',8001))$q$,'22023');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002','Use ghp_'||repeat('a',36))$q$,'22023');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002','-----BEGIN RSA PRIVATE KEY-----')$q$,'22023');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b2')::uuid,'f6000000-0000-0000-0000-000000000002','Wrong workspace')$q$);
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000003','Outsider')$q$);
select pg_temp.denied($q$select public.post_bud_task_reply(null,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002','No id')$q$,'22023');
-- With its question answered, the owner has nothing waiting for a reply.
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001','Unprompted')$q$,'55000');
reset role;
-- The desktop's existing load path shows the reply under the question.
set local role authenticated;
set local request.jwt.claim.sub='f6000000-0000-0000-0000-000000000001';
select pg_temp.check_true((select count(*)=2 from public.bud_conversation(current_setting('test.b')::uuid)),'owner sees question and reply');
select pg_temp.check_true((select role='assistant' and reply_to=current_setting('test.q')::uuid and body='Two pull requests need review.'
 from public.bud_conversation(current_setting('test.b')::uuid) where id=current_setting('test.r')::uuid),'reply answers the question');
-- The desktop answering the same question afterwards gets the task reply back.
select pg_temp.check_true((select (public.append_bud_message(gen_random_uuid(),current_setting('test.b')::uuid,'Late desktop answer',current_setting('test.q')::uuid)).id)=current_setting('test.r')::uuid,'one answer per question');
-- A removed member loses authority and cannot be answered.
select public.remove_member(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000002');
reset role;
set local role aedrova_website;
select pg_temp.check_true((select jsonb_typeof(public.bud_task_authority(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000002',current_setting('test.b')::uuid)->'role'))='null','removed member has no role');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002','Too late')$q$);
reset role;
-- A deleted Bud disappears from authority and cannot reply.
set local role authenticated;
set local request.jwt.claim.sub='f6000000-0000-0000-0000-000000000001';
select set_config('test.q2',gen_random_uuid()::text,true);
select public.append_bud_message(current_setting('test.q2')::uuid,current_setting('test.b')::uuid,'Another question');
select public.remove_workspace_dot(current_setting('test.b')::uuid,current_setting('test.w')::uuid,1);
reset role;
set local role aedrova_website;
select pg_temp.check_true((select jsonb_typeof(public.bud_task_authority(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.b')::uuid)->'bud'))='null','deleted Bud is hidden');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001','After deletion')$q$);
reset role;
rollback;
