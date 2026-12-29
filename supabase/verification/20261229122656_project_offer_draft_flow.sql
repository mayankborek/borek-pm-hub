-- Read-only checks for supabase/migrations/20261229122656_project_offer_draft_flow.sql.
-- Run each query on its own: the SQL Editor shows only the result of the last one.

-- 1. BEFORE and AFTER: note the numbers. They must be the same both times.
select
  (select count(*) from public.pre_projects) as pre_projects,
  (select count(*) from public.project_offers) as offers,
  (select count(*) from public.project_offer_versions) as offer_versions,
  (select count(*) from public.projects) as projects,
  (select count(*) from public.stakeholders) as stakeholders,
  (select version_num from public.alembic_version) as alembic_version; -- 0054

-- 2. BEFORE: ready = true. False: it was applied already, or the schema is not the expected one.
select
  (select version_num from public.alembic_version) = '0054'
  and exists (
    select from pg_constraint
    where conrelid = 'public.project_offers'::regclass and conname = 'ck_project_offers_status'
  )
  and not exists (
    select from information_schema.columns
    where table_schema = 'public' and table_name = 'project_offer_versions'
      and column_name in ('sent_by', 'sent_at', 'edited_by', 'edited_at')
  ) as ready;

-- 3. AFTER: every row has ok = true.
select 'four new columns, all optional' as check_name, count(*) = 4 as ok
from information_schema.columns
where table_schema = 'public' and table_name = 'project_offer_versions' and is_nullable = 'YES'
  and (column_name, data_type) in (
    ('sent_by', 'uuid'), ('edited_by', 'uuid'),
    ('sent_at', 'timestamp with time zone'), ('edited_at', 'timestamp with time zone')
  )
union all
select 'five constraints, all validated', count(*) = 5 and bool_and(convalidated)
from pg_constraint
where connamespace = 'public'::regnamespace
  and conname in (
    'ck_project_offers_status',
    'fk_project_offer_versions_sent_by_users', 'fk_project_offer_versions_edited_by_users',
    'ck_project_offer_versions_sent_pair', 'ck_project_offer_versions_edited_pair'
  )
union all
select 'status allows ' || s, pg_get_constraintdef(c.oid) like '%''' || s || '''%'
from pg_constraint as c
cross join unnest(array['reading', 'failed', 'draft', 'locked', 'sent', 'accepted', 'incomplete']) as s
where c.conrelid = 'public.project_offers'::regclass and c.conname = 'ck_project_offers_status'
union all
select 'RLS is on: ' || relname, relrowsecurity
from pg_class
where oid in (
  'public.pre_projects'::regclass, 'public.project_offers'::regclass,
  'public.project_offer_versions'::regclass, 'public.pre_project_documents'::regclass
)
union all
select 'no policy opens these tables', count(*) = 0
from pg_policies
where schemaname = 'public'
  and tablename in
    ('pre_projects', 'project_offers', 'project_offer_versions', 'pre_project_documents');

-- 4. AFTER: sent offers without a sender (no entry in the audit log). Expected: no rows.
select o.id, o.status
from public.project_offers as o
join public.project_offer_versions as v on v.offer_id = o.id and v.number = o.current_version
where o.status in ('sent', 'accepted') and v.sent_at is null;
