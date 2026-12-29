-- Undoes supabase/migrations/20261229224500_borek_reports.sql.
--
-- First put the backend back to the version before CR2. Reports of the two new types become type
-- "other", the only type of the older version that can hold them; none is deleted.
-- Lost by the rollback: reviewed_by and reviewed_at (the audit log keeps its entries).

begin;

set local lock_timeout = '5s';

alter table public.project_reports
  drop constraint ck_project_reports_reviewed_pair,
  drop constraint fk_project_reports_reviewed_by_users,
  drop column reviewed_at,
  drop column reviewed_by,
  drop constraint ck_project_reports_kind;

update public.project_reports set kind = 'other' where kind in ('steering', 'ai');

alter table public.project_reports
  add constraint ck_project_reports_kind check (
    kind in ('tasks', 'milestones', 'change_requests', 'project_status', 'other')
  );

commit;

-- Only when it was applied with "supabase db push", also run on your machine:
--   supabase migration repair --status reverted 20261229224500
