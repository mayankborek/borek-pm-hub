-- Read-only checks for supabase/migrations/20261229224500_borek_reports.sql.
-- Run each query on its own: the SQL Editor shows only the result of the last one.

-- 1. BEFORE and AFTER: note the numbers. They must be the same both times.
select
  (select count(*) from public.project_reports) as reports,
  (select version_num from public.alembic_version) as alembic_version; -- 0054

-- 2. BEFORE: ready = true. False: it was applied already, or the schema is not the expected one.
select
  (select version_num from public.alembic_version) = '0054'
  and exists (
    select from pg_constraint
    where conrelid = 'public.project_reports'::regclass and conname = 'ck_project_reports_kind'
  )
  and not exists (
    select from information_schema.columns
    where table_schema = 'public' and table_name = 'project_reports'
      and column_name in ('reviewed_by', 'reviewed_at')
  ) as ready;

-- 3. AFTER: every row has ok = true.
select 'two new columns, both optional' as check_name, count(*) = 2 as ok
from information_schema.columns
where table_schema = 'public' and table_name = 'project_reports' and is_nullable = 'YES'
  and (column_name, data_type) in (
    ('reviewed_by', 'uuid'), ('reviewed_at', 'timestamp with time zone')
  )
union all
select 'three constraints, all validated', count(*) = 3 and bool_and(convalidated)
from pg_constraint
where conrelid = 'public.project_reports'::regclass
  and conname in (
    'ck_project_reports_kind', 'ck_project_reports_reviewed_pair',
    'fk_project_reports_reviewed_by_users'
  )
union all
select 'kind allows ' || k, pg_get_constraintdef(c.oid) like '%''' || k || '''%'
from pg_constraint as c
cross join unnest(array['tasks', 'milestones', 'change_requests', 'project_status', 'other', 'steering', 'ai']) as k
where c.conrelid = 'public.project_reports'::regclass and c.conname = 'ck_project_reports_kind';
