begin;
insert into auth.users(id,email,email_confirmed_at) values
 ('b4000000-0000-0000-0000-000000000001','intro-owner@test.local',now()),
 ('b4000000-0000-0000-0000-000000000002','intro-member@test.local',now()),
 ('b4000000-0000-0000-0000-000000000003','intro-outsider@test.local',now());

do $$
declare owner uuid := 'b4000000-0000-0000-0000-000000000001';
 member uuid := 'b4000000-0000-0000-0000-000000000002';
 outsider uuid := 'b4000000-0000-0000-0000-000000000003';
 w uuid; other_w uuid; c uuid; bud uuid; foreign_bud uuid;
 first_id uuid := gen_random_uuid(); again uuid; posted uuid; wakes integer;
begin
 perform set_config('request.jwt.claim.sub', owner::text, true);
 set local role authenticated;
 w := public.onboard_workspace('Bud introductions fixture', 'Aedrova', 'codex');
 reset role;
 perform set_config('request.jwt.claim.sub', outsider::text, true);
 set local role authenticated;
 other_w := public.onboard_workspace('Other introductions fixture', 'Aedrova', 'codex');
 reset role;
 select id into c from public.channels where workspace_id=w and name='general';
 insert into public.workspace_members values (w,member,'member');
 alter table public.workspace_dots disable trigger workspace_bud_capacity;
 insert into public.workspace_dots(workspace_id,provider,resource,name,color,shape,created_by)
  values(w,'github','o/intro','Orbit','#4388F5','round',owner) returning id into bud;
 insert into public.workspace_dots(workspace_id,provider,resource,name,color,shape,created_by)
  values(other_w,'github','o/foreign','Pixel','#4388F5','round',outsider) returning id into foreign_bud;
 alter table public.workspace_dots enable trigger workspace_bud_capacity;
 select count(*) into wakes from realtime.test_events where topic='user:'||member::text;

 -- The owner posts once; a second call answers with the same message and adds nothing.
 perform set_config('request.jwt.claim.sub', owner::text, true);
 set local role authenticated;
 posted := public.post_bud_introduction(first_id,w,c,bud,'Hi, I''m Orbit, your Navigator Bud.','{"appearance":"builder"}');
 assert posted = first_id, 'first introduction returns its id';
 again := public.post_bud_introduction(gen_random_uuid(),w,c,bud,'Hi again','{}');
 assert again = first_id, 'a second introduction returns the first one';

 -- Everyone who can read the conversation sees it, as the Bud.
 perform set_config('request.jwt.claim.sub', member::text, true);
 assert exists(select 1 from public.agent_reply_history where id=first_id and shared and agent_name='Orbit'),
  'members see the shared introduction';
 assert (select count(*) from public.agent_reply_history where workspace_id=w and agent_name='Orbit')=1,
  'only one introduction exists';

 -- A plain member cannot post one.
 begin
  perform public.post_bud_introduction(gen_random_uuid(),w,c,bud,'Hello','{}');
  raise exception 'FAIL: a member posted an introduction';
 exception when insufficient_privilege then null;
 end;

 -- Credentials are refused, and a Bud from another workspace is refused.
 perform set_config('request.jwt.claim.sub', owner::text, true);
 begin
  perform public.post_bud_introduction(gen_random_uuid(),w,c,foreign_bud,'Hello','{}');
  raise exception 'FAIL: another workspace''s Bud was introduced';
 exception when insufficient_privilege then null;
 end;
 reset role;
 delete from public.bud_introductions where dot_id=bud;
 set local role authenticated;
 begin
  perform public.post_bud_introduction(gen_random_uuid(),w,c,bud,'token gh'||'p_'||'abcdefghijklmnopqrstuvwxyz0123456789','{}');
  raise exception 'FAIL: a credential was posted';
 exception when invalid_parameter_value then null;
 end;
 reset role;
 assert (select count(*) from realtime.test_events where topic='user:'||member::text)>wakes,
  'members are woken when an introduction arrives';
end $$;
rollback;
