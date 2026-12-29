-- Undoes supabase/migrations/20261229122656_project_offer_draft_flow.sql.
--
-- First put the backend back to the version before CR1. This stops, and changes nothing, while an
-- offer has one of the new statuses: the old backend cannot read those. Decide per offer what
-- happens to it; none is deleted or converted here.
-- Lost by the rollback: sent_by, sent_at, edited_by, edited_at (the audit log keeps its entries).

begin;

set local lock_timeout = '5s';

do $$
declare
  waiting integer;
begin
  lock table public.project_offers in share row exclusive mode;
  select count(*) into waiting
  from public.project_offers
  where status in ('reading', 'failed', 'draft');
  if waiting > 0 then
    raise exception 'Rollback stopped: % offer(s) are in status reading, failed or draft.', waiting;
  end if;
end
$$;

alter table public.project_offer_versions
  drop constraint ck_project_offer_versions_edited_pair,
  drop constraint ck_project_offer_versions_sent_pair,
  drop constraint fk_project_offer_versions_edited_by_users,
  drop constraint fk_project_offer_versions_sent_by_users,
  drop column edited_at,
  drop column edited_by,
  drop column sent_at,
  drop column sent_by;

alter table public.project_offers
  drop constraint ck_project_offers_status,
  add constraint ck_project_offers_status check (
    status in ('locked', 'sent', 'accepted', 'incomplete')
  );

commit;

-- Only when it was applied with "supabase db push", also run on your machine:
--   supabase migration repair --status reverted 20261229122656
