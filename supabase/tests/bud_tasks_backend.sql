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
-- Owner sets up a workspace with a Bud and asks it two private questions.
set local role authenticated;
set local request.jwt.claim.sub='f6000000-0000-0000-0000-000000000001';
select set_config('test.w',public.onboard_workspace('Bud tasks','Aedrova','codex')::text,true);
select set_config('test.b',(public.save_workspace_bud(null,current_setting('test.w')::uuid,0,'github','owner/repo','Builder')).id::text,true);
select set_config('test.q',gen_random_uuid()::text,true);
select public.append_bud_message(current_setting('test.q')::uuid,current_setting('test.b')::uuid,'Review the open pull requests');
select set_config('test.later',gen_random_uuid()::text,true);
select public.append_bud_message(current_setting('test.later')::uuid,current_setting('test.b')::uuid,'A later question');
select set_config('test.invite',public.create_invitation(current_setting('test.w')::uuid,'bud-task-member@test.local','member'),true);
set local request.jwt.claim.sub='f6000000-0000-0000-0000-000000000002';
select public.accept_invitation(current_setting('test.invite'));
select set_config('test.mq',gen_random_uuid()::text,true);
select public.append_bud_message(current_setting('test.mq')::uuid,current_setting('test.b')::uuid,'Member question');
-- An outsider owns a different workspace and Bud.
set local request.jwt.claim.sub='f6000000-0000-0000-0000-000000000003';
select set_config('test.w2',public.onboard_workspace('Elsewhere','Aedrova','codex')::text,true);
select set_config('test.b2',(public.save_workspace_bud(null,current_setting('test.w2')::uuid,0,'github','other/repo','Other')).id::text,true);
reset role;
-- A second Bud in the same workspace. The Free plan allows one, so the capacity trigger is
-- paused for this direct insert only.
alter table public.workspace_dots disable trigger workspace_bud_capacity;
with x as (insert into public.workspace_dots(workspace_id,provider,resource,name)
 values(current_setting('test.w')::uuid,'github','owner/docs','Writer') returning id)
select set_config('test.b3',(select id::text from x),true);
alter table public.workspace_dots enable trigger workspace_bud_capacity;
set local role authenticated;
set local request.jwt.claim.sub='f6000000-0000-0000-0000-000000000001';
select set_config('test.oq3',gen_random_uuid()::text,true);
select public.append_bud_message(current_setting('test.oq3')::uuid,current_setting('test.b3')::uuid,'Question for the Writer');
-- Signed-in users cannot call the backend functions, even for themselves.
select pg_temp.denied($q$select public.bud_task_authority(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.b')::uuid)$q$);
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.q')::uuid,'spoofed')$q$);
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
-- The reply answers the named question (not the latest one), once.
select set_config('test.r',gen_random_uuid()::text,true);
select pg_temp.check_true(public.post_bud_task_reply(current_setting('test.r')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.q')::uuid,'Two pull requests need review.')=current_setting('test.r')::uuid,'reply returns its id');
select pg_temp.check_true(public.post_bud_task_reply(current_setting('test.r')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.q')::uuid,'Two pull requests need review.')=current_setting('test.r')::uuid,'retry is idempotent');
-- Reusing the id differently, or answering an answered question again, is a conflict.
select pg_temp.denied($q$select public.post_bud_task_reply(current_setting('test.r')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.q')::uuid,'Changed answer')$q$,'23505');
select pg_temp.denied($q$select public.post_bud_task_reply(current_setting('test.r')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.later')::uuid,'Two pull requests need review.')$q$,'23505');
select pg_temp.denied($q$select public.post_bud_task_reply(current_setting('test.r')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002',current_setting('test.mq')::uuid,'Two pull requests need review.')$q$,'23505');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.q')::uuid,'A second answer')$q$,'23505');
-- The question must be the assigner's own, to this Bud, and a question.
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.mq')::uuid,'Not your question')$q$,'55000');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.oq3')::uuid,'Wrong Bud')$q$,'55000');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.r')::uuid,'Reply to a reply')$q$,'55000');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001',gen_random_uuid(),'Missing question')$q$,'55000');
-- Bounds, credentials and missing ids.
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002',current_setting('test.mq')::uuid,'   ')$q$,'22023');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002',current_setting('test.mq')::uuid,repeat('x',8001))$q$,'22023');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002',current_setting('test.mq')::uuid,'Use gh'||'p_'||repeat('a',36))$q$,'22023');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002',current_setting('test.mq')::uuid,'-----BEGIN RSA '||'PRIVATE KEY-----')$q$,'22023');
select pg_temp.denied($q$select public.post_bud_task_reply(null,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002',current_setting('test.mq')::uuid,'No id')$q$,'22023');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002',null,'No question')$q$,'22023');
-- Membership and Bud availability have distinct refusals.
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000003',current_setting('test.mq')::uuid,'Outsider')$q$,'42501');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b2')::uuid,'f6000000-0000-0000-0000-000000000002',current_setting('test.mq')::uuid,'Wrong workspace')$q$,'P0002');
-- Another user's question is answered in their own conversation.
select set_config('test.r2',gen_random_uuid()::text,true);
select public.post_bud_task_reply(current_setting('test.r2')::uuid,current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002',current_setting('test.mq')::uuid,'Member answer');
reset role;
-- The desktop's existing load path shows the reply under the right question.
set local role authenticated;
set local request.jwt.claim.sub='f6000000-0000-0000-0000-000000000001';
select pg_temp.check_true((select count(*)=3 from public.bud_conversation(current_setting('test.b')::uuid)),'owner sees both questions and the reply');
select pg_temp.check_true((select role='assistant' and reply_to=current_setting('test.q')::uuid and body='Two pull requests need review.'
 from public.bud_conversation(current_setting('test.b')::uuid) where id=current_setting('test.r')::uuid),'reply answers the named question, not the latest');
-- The desktop answering the same question afterwards gets the task reply back.
select pg_temp.check_true((select (public.append_bud_message(gen_random_uuid(),current_setting('test.b')::uuid,'Late desktop answer',current_setting('test.q')::uuid)).id)=current_setting('test.r')::uuid,'one answer per question');
-- A removed member gets the not-a-member refusal.
select public.remove_member(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000002');
reset role;
set local role aedrova_website;
select pg_temp.check_true((select jsonb_typeof(public.bud_task_authority(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000002',current_setting('test.b')::uuid)->'role'))='null','removed member has no role');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000002',current_setting('test.mq')::uuid,'Too late')$q$,'42501');
reset role;
-- A deleted Bud disappears from authority and gets the Bud-unavailable refusal.
set local role authenticated;
set local request.jwt.claim.sub='f6000000-0000-0000-0000-000000000001';
select public.remove_workspace_dot(current_setting('test.b')::uuid,current_setting('test.w')::uuid,1);
reset role;
set local role aedrova_website;
select pg_temp.check_true((select jsonb_typeof(public.bud_task_authority(current_setting('test.w')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.b')::uuid)->'bud'))='null','deleted Bud is hidden');
select pg_temp.denied($q$select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,'f6000000-0000-0000-0000-000000000001',current_setting('test.later')::uuid,'After deletion')$q$,'P0002');
reset role;
rollback;
