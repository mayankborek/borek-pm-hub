-- CR1 (Project Offer in Pre-Projects): an offer is read by AI and edited before it is sent.
--
-- Builds on the schema of Alembic revision 0054. Only adds: no row, column or relationship is
-- removed, and the backend that is running now keeps working after it.
--
-- project_offers.status, three new values (at most 10 characters, the length of the column):
--   reading  uploaded, AI is reading it          shown as "Reading"
--   failed   it could not be read                shown as "Could not read"
--   draft    read, may be edited until it is sent   shown as "Check and send"
-- The existing values stay: sent, accepted, locked (offers added to a delivery project) and
-- incomplete. Existing offers keep their status.
--
-- project_offer_versions: who sent and who last edited the offer, and when. Reused as they are:
--   extraction (jsonb)  the full result of the AI; also the page count or the reason it failed
--   form (jsonb)        the draft with the edits, from which the project is created
--
-- Row Level Security: unchanged. It is on for both tables without a policy, so the Data API roles
-- (anon, authenticated) reach no row; the backend connects as the owner and checks every access.

begin;

-- Give up instead of making the running application wait behind this migration.
set local lock_timeout = '5s';

alter table public.project_offers
  drop constraint ck_project_offers_status,
  add constraint ck_project_offers_status check (
    status in ('reading', 'failed', 'draft', 'locked', 'sent', 'accepted', 'incomplete')
  );

alter table public.project_offer_versions
  add column sent_by uuid,
  add column sent_at timestamptz,
  add column edited_by uuid,
  add column edited_at timestamptz,
  add constraint fk_project_offer_versions_sent_by_users
    foreign key (sent_by) references public.users (id),
  add constraint fk_project_offer_versions_edited_by_users
    foreign key (edited_by) references public.users (id),
  add constraint ck_project_offer_versions_sent_pair
    check ((sent_by is null) = (sent_at is null)),
  add constraint ck_project_offer_versions_edited_pair
    check ((edited_by is null) = (edited_at is null));

-- Offers sent before this migration: who and when is in the audit log.
update public.project_offer_versions as v
set sent_by = sent.actor_id, sent_at = sent.at
from public.project_offers as o
cross join lateral (
  select e.actor_id, e.at
  from public.audit_events as e
  where e.entity_type = 'offer'
    and e.entity_id = o.id
    and e.action = 'offer.status_changed'
    and e.after ->> 'status' = 'sent'
    and e.actor_id is not null
  order by e.at desc
  limit 1
) as sent
where v.offer_id = o.id
  and v.number = o.current_version
  and o.status in ('sent', 'accepted');

commit;
