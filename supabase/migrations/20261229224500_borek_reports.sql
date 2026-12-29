-- CR2 (Reports in Borek CI and AI reports): two more report types, and who reviewed an AI report.
--
-- Builds on the schema of Alembic revision 0054. Only adds: no row, column or relationship is
-- removed, and the backend that is running now keeps working after it.
--
-- project_reports.kind, two new values:
--   steering  Steering summary, for the project team and management only
--   ai        AI report in the Borek layout
-- project_reports.reviewed_by / reviewed_at: the person who checked an AI report, and when. Empty
-- for every existing report.
--
-- Row Level Security: unchanged.

begin;

-- Give up instead of making the running application wait behind this migration.
set local lock_timeout = '5s';

alter table public.project_reports
  drop constraint ck_project_reports_kind,
  add constraint ck_project_reports_kind check (
    kind in ('tasks', 'milestones', 'change_requests', 'project_status', 'other', 'steering', 'ai')
  ),
  add column reviewed_by uuid,
  add column reviewed_at timestamptz,
  add constraint fk_project_reports_reviewed_by_users
    foreign key (reviewed_by) references public.users (id),
  add constraint ck_project_reports_reviewed_pair
    check ((reviewed_by is null) = (reviewed_at is null));

commit;
