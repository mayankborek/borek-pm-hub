import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ListPager } from '@/features/admin/AdminUi';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { usePreProjects, useWaitingOffers, type PreProjectListItem } from './preProjectsApi';
import './offerCards.css';

const PAGE_SIZE = 6;
const date = (iso: string) => new Date(iso).toLocaleDateString(document.documentElement.lang === 'de' ? 'de-DE' : 'en-GB', { day: '2-digit', month: 'short', year: 'numeric' });

/** Step 3 of CR 1, the start of it: the offers sent to the signed-in Project Manager that they have not accepted yet. */
export function WaitingOffers({ to }: { to: (id: string) => string }) {
  const { t } = usePrefs();
  const [page, setPage] = useState(1);
  const list = usePreProjects({ q: '', status: '', offerStatus: 'sent', page, pageSize: PAGE_SIZE });
  const waiting = useWaitingOffers().data;
  const items = list.data?.items ?? [];
  const total = list.data?.total;
  const count = total ?? waiting ?? 0;
  const pages = Math.max(1, Math.ceil((total ?? 0) / PAGE_SIZE));
  useEffect(() => {
    if (total !== undefined && page > pages) setPage(pages); // the last one on this page was accepted
  }, [total, page, pages]);

  return (
    <>
      <div className="workdesk-heading">
        <div>
          <h2 id="pm-pre-title">{count ? t(count === 1 ? '1 offer ready to become a project' : '{n} offers ready to become a project', { n: count }) : t('Pre-Projects')}</h2>
          {count > 0 && <p>{t('Project offers sent to you by an Account Manager or Manager.')}</p>}
        </div>
      </div>
      <section className="offer-cards" aria-labelledby="pm-pre-title" aria-busy={list.isFetching}>
        {list.isError ? (
          <div className="offer-cards-note" role="alert">
            <h3>{t('We couldn’t load your offers')}</h3>
            <p>{t('Check your connection and try again.')}</p>
            <button type="button" className="pm-desk-link" onClick={() => void list.refetch()}>{t('Try again')}</button>
          </div>
        ) : !list.data ? (
          <div className="offer-cards-note" role="status"><p>{t('Loading your offers…')}</p></div>
        ) : !total ? (
          <div className="offer-cards-note">
            <h3>{t('No offers are waiting for you')}</h3>
            <p>{t('When an Account Manager sends you an offer, it appears here in Pre-Projects and in your notifications.')}</p>
          </div>
        ) : (
          <>
            <ul>{items.map((r) => <Card key={r.id} record={r} to={to(r.id)} />)}</ul>
            {pages > 1 && <ListPager paged={{ shown: items, start: (page - 1) * PAGE_SIZE, current: page, pages, total, setPage }} label="Showing {from}–{to} of {total} offers" />}
          </>
        )}
      </section>
    </>
  );
}

function Card({ record: r, to }: { record: PreProjectListItem; to: string }) {
  const { t } = usePrefs();
  const offer = r.offer;
  const client = offer?.client ?? r.client_name;
  const from = [offer?.sent_by && t('From {name}', { name: offer.sent_by.name }), offer?.sent_at && date(offer.sent_at)].filter(Boolean).join(' · ');
  return (
    <li className="offer-item">
      {from && <p className="offer-item-from">{from}</p>}
      <h3 id={`offer-${r.id}`}>{client}</h3>
      {offer?.project_name && <p className="offer-item-project">{offer.project_name}</p>}
      {offer?.summary && <p className="offer-item-summary">{offer.summary}</p>}
      <footer>
        {offer && (
          <p>
            {t(offer.phases === 1 ? '1 phase' : '{n} phases', { n: offer.phases })} · {t(offer.milestones === 1 ? '1 milestone' : '{n} milestones', { n: offer.milestones })}
            {offer.start_date && offer.end_date && <><br />{t('{from} to {to}', { from: date(offer.start_date), to: date(offer.end_date) })}</>}
          </p>
        )}
        <Link className="btn" to={to} aria-describedby={`offer-${r.id}`}>{t('Open offer')}</Link>
      </footer>
    </li>
  );
}
