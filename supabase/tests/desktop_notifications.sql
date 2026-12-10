begin;
insert into auth.users(id,email,email_confirmed_at,raw_user_meta_data) values
 ('f9000000-0000-0000-0000-000000000001','notify-owner@test.local',now(),'{"full_name":"Olive"}'),
 ('f9000000-0000-0000-0000-000000000002','notify-member@test.local',now(),'{"full_name":"Maya"}'),
 ('f9000000-0000-0000-0000-000000000003','notify-outsider@test.local',now(),'{}');
create or replace function pg_temp.check_true(ok boolean,description text) returns void language plpgsql as $$
begin if ok is distinct from true then raise exception 'FAIL: %',description; end if; end $$;
create or replace function pg_temp.denied(statement text,code text default '42501') returns void language plpgsql as $$
declare actual text;
begin begin execute statement; exception when others then get stacked diagnostics actual=returned_sqlstate;
 if actual=code then return; end if; raise; end; raise exception 'FAIL: unauthorized action succeeded: %',statement; end $$;
create or replace function pg_temp.feed() returns jsonb language sql as $$
 select public.notification_feed(null)->'notifications'
$$;
create or replace function pg_temp.has(feed jsonb,k text) returns boolean language sql as $$
 select exists(select 1 from jsonb_array_elements(feed) e where e->>'key'=k)
$$;
create or replace function pg_temp.item(feed jsonb,k text) returns jsonb language sql as $$
 select e from jsonb_array_elements(feed) e where e->>'key'=k
$$;

-- The owner makes a workspace with a Bud and invites an existing account.
set local role authenticated;
set local request.jwt.claim.sub='f9000000-0000-0000-0000-000000000001';
select set_config('test.w',public.onboard_workspace('Notify','Aedrova','codex')::text,true);
select set_config('test.b',(public.save_workspace_bud(null,current_setting('test.w')::uuid,0,'github','owner/repo','Builder')).id::text,true);
select set_config('test.general',(select id::text from public.channels where workspace_id=current_setting('test.w')::uuid and name='general'),true);
select set_config('test.invite',public.create_invitation(current_setting('test.w')::uuid,'notify-member@test.local','member'),true);

-- The invitee hears about it before joining; the notification names no workspace.
set local request.jwt.claim.sub='f9000000-0000-0000-0000-000000000002';
select pg_temp.check_true((select count(*) from jsonb_array_elements(pg_temp.feed()) e
 where e->>'type'='people.invite' and e->'workspace_id'='null'::jsonb and e->'destination'->>'view'='invites')=1,
 'invitee sees one invitation');
select public.accept_invitation(current_setting('test.invite'));
-- The member mentions the owner, who gets a chat notification in the shared feed.
select public.send_message(gen_random_uuid(),current_setting('test.general')::uuid,
 'Hi <@f9000000-0000-0000-0000-000000000001|Olive>, can you review?');
set local request.jwt.claim.sub='f9000000-0000-0000-0000-000000000001';
select set_config('test.mention',(select e->>'key' from jsonb_array_elements(pg_temp.feed()) e where e->>'chat_kind'='mention'),true);
select pg_temp.check_true(current_setting('test.mention') like 'chat:%','owner sees the mention');
select pg_temp.check_true(pg_temp.item(pg_temp.feed(),current_setting('test.mention'))->>'body'='Hi @Olive, can you review?','mention markup is readable');
select pg_temp.check_true(pg_temp.item(pg_temp.feed(),current_setting('test.mention'))->>'title'='Maya mentioned you','mention title names the sender');
select pg_temp.check_true(pg_temp.item(pg_temp.feed(),current_setting('test.mention'))->'destination'->>'channel_id'=current_setting('test.general'),'mention leads to its channel');

-- The desktop records a local event for its person; others never see it.
select public.record_notification(jsonb_build_object('key','build:1:done','type','ai.build_done',
 'title','Build finished','body','3 checks passed','workspace_id',current_setting('test.w'),
 'destination',jsonb_build_object('workspace_id',current_setting('test.w'),'build_id','1')));
select public.record_notification(jsonb_build_object('key','build:1:done','type','ai.build_done','title','Again'));
select pg_temp.check_true((select count(*) from jsonb_array_elements(pg_temp.feed()) e where e->>'key'='build:1:done')=1,'recording is idempotent');
select pg_temp.check_true(pg_temp.item(pg_temp.feed(),'build:1:done')->>'title'='Build finished','first record wins');
reset role;
select pg_temp.check_true((select count(*) from realtime.test_events where topic='user:f9000000-0000-0000-0000-000000000001')>0,'devices are woken');
set local role authenticated;
set local request.jwt.claim.sub='f9000000-0000-0000-0000-000000000001';
select pg_temp.denied($q$select public.record_notification(jsonb_build_object('key','x','type','people.mention','title','Fake'))$q$,'22023');
select pg_temp.denied($q$select public.record_notification(jsonb_build_object('key','x','type','ai.nonsense','title','Fake'))$q$,'23514');
select pg_temp.denied($q$select public.notification_action('delete',array['build:1:done'])$q$,'22023');
-- No direct table access.
select pg_temp.denied($q$select count(*) from public.user_notifications$q$);

-- Read state follows the person: reading here marks both kinds read for every device.
select public.notification_action('read',array['build:1:done',current_setting('test.mention')]);
select pg_temp.check_true((pg_temp.item(pg_temp.feed(),'build:1:done')->>'read')::boolean,'own record read');
select pg_temp.check_true((pg_temp.item(pg_temp.feed(),current_setting('test.mention'))->>'read')::boolean,'chat notification read');
select public.notification_action('dismiss',array[current_setting('test.mention')]);
select pg_temp.check_true((pg_temp.item(pg_temp.feed(),current_setting('test.mention'))->>'dismissed')::boolean,'chat notification dismissed');

-- Another person cannot read or change these.
set local request.jwt.claim.sub='f9000000-0000-0000-0000-000000000003';
select pg_temp.check_true(not pg_temp.has(pg_temp.feed(),'build:1:done'),'outsider sees nothing');
select pg_temp.denied($q$select public.record_notification(jsonb_build_object('key','y','type','ai.build_done','title','Mine','workspace_id',current_setting('test.w')))$q$);
select public.notification_action('dismiss',array['build:1:done']);
set local request.jwt.claim.sub='f9000000-0000-0000-0000-000000000001';
select pg_temp.check_true(not (pg_temp.item(pg_temp.feed(),'build:1:done')->>'dismissed')::boolean,'outsider cannot dismiss');

-- A Bud's background reply notifies the person who asked; the person's own messages do not.
select set_config('test.q',gen_random_uuid()::text,true);
select public.append_bud_message(current_setting('test.q')::uuid,current_setting('test.b')::uuid,'Review the open pull requests');
reset role;
set local role aedrova_website;
select set_config('request.jwt.claim.sub','',true);
select public.post_bud_task_reply(gen_random_uuid(),current_setting('test.w')::uuid,current_setting('test.b')::uuid,
 'f9000000-0000-0000-0000-000000000001',current_setting('test.q')::uuid,'Two pull requests need review.');
reset role;
set local role authenticated;
set local request.jwt.claim.sub='f9000000-0000-0000-0000-000000000001';
select pg_temp.check_true((select count(*) from jsonb_array_elements(pg_temp.feed()) e where e->>'type'='bud.task_done'
 and e->'destination'->>'bud_id'=current_setting('test.b'))=1,'Bud task reply notifies the asker');

-- A member who leaves no longer sees notifications for that workspace.
reset role;
insert into public.user_notifications(user_id,workspace_id,key,type,title)
 values('f9000000-0000-0000-0000-000000000002',current_setting('test.w')::uuid,'left:1','workspace.status','Before leaving');
delete from public.workspace_members where workspace_id=current_setting('test.w')::uuid and user_id='f9000000-0000-0000-0000-000000000002';
set local role authenticated;
set local request.jwt.claim.sub='f9000000-0000-0000-0000-000000000002';
select pg_temp.check_true(not pg_temp.has(pg_temp.feed(),'left:1'),'former member cannot see workspace notifications');
rollback;
