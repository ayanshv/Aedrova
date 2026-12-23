-- Apply only on Aedrova Staging after 202612170001. No client or profile data leaves Postgres.
begin;
create extension if not exists pg_cron;
create extension if not exists pg_net;
create or replace function aedrova_private.dispatch_due_watches() returns void
language plpgsql security definer set search_path='' as $$
declare token uuid; request bigint;
begin
 if not pg_try_advisory_xact_lock(164838001) then return; end if;
 delete from aedrova_private.watch_dispatch where created_at<now()-interval '24 hours';
 if exists(select from aedrova_private.watch_dispatch where created_at>now()-interval '90 seconds')
 or not exists(select from aedrova_private.bud_missions m
 join aedrova_private.personal_buds b on b.id=m.bud_id and m.workspace=b.workspace_id
 join public.workspace_members u using(workspace_id,user_id)
 where m.enabled and m.due<=now() and u.role in ('owner','admin','member')
 and (b.settings->'capabilities')?'research') then return; end if;
 insert into aedrova_private.watch_dispatch default values returning ticket into token;
 select net.http_post(url:='https://aedrova-beta-staging.onrender.com/internal/bud-dispatch',
 body:=jsonb_build_object('ticket',token),timeout_milliseconds:=120000) into request;
 update aedrova_private.watch_dispatch set request_id=request where ticket=token;
end $$;
revoke all on function aedrova_private.dispatch_due_watches() from public,anon,authenticated;
select cron.schedule('aedrova-staging-due-watches','* * * * *','select aedrova_private.dispatch_due_watches()');
select 'due_scheduler_ready' as result;
commit;
