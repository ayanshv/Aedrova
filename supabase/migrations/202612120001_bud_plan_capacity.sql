begin;

create or replace function aedrova_private.bud_capacity(w uuid) returns jsonb
language plpgsql volatile security definer set search_path='' as $$
declare root uuid:=aedrova_private.billing_root(w); bill jsonb; tier text:='free';
 lim integer:=1; used integer; epoch bigint:=extract(epoch from now())::bigint;
begin
 if to_regclass('aedrova_billing.billing') is not null then
  execute 'select to_jsonb(b) from aedrova_billing.billing b where workspace=$1'
  into bill using root::text;
 end if;
 if bill->>'status' in ('active','trialing')
 and coalesce((bill->>'period_end')::bigint,0)>epoch
 and coalesce((bill->>'period_start')::bigint,0)<=epoch then
  case bill->>'plan'
   when 'monthly' then tier:='pro'; lim:=3;
   when 'annual' then tier:='team'; lim:=5;
   when 'enterprise' then
    tier:='enterprise';
    select capacity into lim from aedrova_private.enterprise_bud_limits where workspace_id=root;
    lim:=coalesce(lim,0);
   else null;
  end case;
 end if;
 with recursive spaces(id) as (select root union all
 select p.workspace_id from public.workspace_parents p join spaces s on p.parent_id=s.id)
 select count(*) into used from public.workspace_dots d join spaces s on d.workspace_id=s.id
 where d.deleted_at is null;
 return jsonb_build_object('plan',tier,'limit',lim,'used',used,'remaining',greatest(0,lim-used));
end $$;

commit;
