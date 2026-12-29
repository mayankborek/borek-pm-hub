-- Records 20261229122656_project_offer_draft_flow as applied on the hosted Supabase project
-- tpvqobgdkhmhuagmxijc. It was applied by hand on 2026-12-29, so Supabase's migration history does
-- not know it and `supabase db push` would try to run it again.
--
-- Run it once, after approval. It creates the history table of the Supabase CLI if it is missing
-- and adds one row. It touches no application table and is safe to repeat. Same effect as:
--   supabase migration repair --status applied 20261229122656
-- Undo: delete from supabase_migrations.schema_migrations where version = '20261229122656';
begin;
set local lock_timeout = '5s';

do $$
begin
  if (select version_num from public.alembic_version) is distinct from '0054'
    or (
      select count(*) from information_schema.columns
      where table_schema = 'public' and table_name = 'project_offer_versions'
        and column_name in ('sent_by', 'sent_at', 'edited_by', 'edited_at')
    ) <> 4
    or not exists (
      select from pg_constraint
      where conrelid = 'public.project_offers'::regclass and conname = 'ck_project_offers_status'
        and pg_get_constraintdef(oid) like '%''reading''%'
    )
  then
    raise exception 'Migration 20261229122656 is not applied here: is this the right project?';
  end if;
end $$;

create schema if not exists supabase_migrations;
create table if not exists supabase_migrations.schema_migrations (
  version text primary key,
  statements text[],
  name text
);
insert into supabase_migrations.schema_migrations (version, name)
values ('20261229122656', 'project_offer_draft_flow')
on conflict (version) do nothing;

commit;

-- Check: exactly one row, 20261229122656 | project_offer_draft_flow.
select version, name from supabase_migrations.schema_migrations order by version;
