import { useEffect, useRef, useState, type ReactNode } from 'react';
import { initials } from '@/features/admin/AdminUi';
import { dayNumber } from '@/features/portfolioHealth/weeks';
import { describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { OfferAccept, OfferProject } from './OfferAccept';
import { OfferEditForm } from './OfferEditForm';
import { OfferGantt, type GanttLane } from './OfferGantt';
import { OfferSend } from './OfferSend';
import { shortText } from './offerTexts';
import { downloadOffer, offerPdfUrl, type Offer, type OfferDraftContent, type OfferIssue } from './preProjectsApi';
import './offerReview.css';

/** Dates of the offer are calendar days: UTC, so no time zone moves them. */
const date = (iso: string, lang: string) => new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso).toLocaleDateString(lang === 'de' ? 'de-DE' : 'en-GB', { day: 'numeric', month: 'short', year: 'numeric', ...(iso.length === 10 && { timeZone: 'UTC' }) });
const lower = (s: string | null) => (s ?? '').toLowerCase();

type Found = OfferIssue & { warning: boolean };

/** What the server found, in the user's language: the texts with names in them are put together here. */
function useIssueText(offer: Offer, draft: OfferDraftContent) {
  const accepting = offer.status === 'sent';
  const { t } = usePrefs();
  const { client_organisation: client, account_manager: am } = offer.assignment ?? {};
  return ({ field, issue, message }: OfferIssue): string => {
    const milestone = field.startsWith('milestones.') ? draft.milestones[Number(field.split('.')[1])] : undefined;
    if (issue === 'unknown_phase' && milestone) return t('Milestone “{title}”: the phase “{phase}” is not in the list.', { title: milestone.title, phase: milestone.phase ?? '' });
    if (issue === 'unknown_client' && accepting) return t('“{client}” is not an active client any more. An Administrator has to activate it again.', { client: client?.name ?? draft.client ?? '' });
    if (issue === 'unknown_client' && client) return t('“{client}” is not an active client any more. Select another one.', { client: client.name });
    if (issue === 'client_exists' && draft.client) return t('There is a client “{client}” already. Accepting the offer uses it; select it to check its Account Manager.', { client: draft.client });
    if (issue === 'client_archived' && draft.client) return t('The client “{client}” is archived. The project can’t be created for it.', { client: draft.client });
    if (issue === 'client_differs' && offer.reading?.client) return t('The offer names the client “{client}”. The client of this Pre-Project was kept.', { client: offer.reading.client });
    if (issue === 'inactive_account_manager' && am) return t('{name} is not an active Account Manager any more. A Manager can choose another one.', { name: am.name });
    if (issue === 'not_their_client' && am && client) return t('{name} is not an Account Manager of “{client}” and will not see the project. This is changed on the client.', { name: am.name, client: client.name });
    return t(message);
  };
}

function Flags({ found }: { found: Found[] }) {
  const { t } = usePrefs();
  // Two dates of one row outside the period are one thing to look at.
  const shown = found.filter((f, i) => found.findIndex((o) => shortText(o) === shortText(f)) === i);
  return shown.map((f) => <span key={shortText(f)} className={`offer-flag${f.warning ? ' is-warning' : ''}`}>{t(shortText(f))}</span>);
}

/** `phases.2.end_date` is shown on the row, everything else on its field. */
const anchor = (field: string) => `offer-${/^(phases|milestones)\.\d+/.exec(field)?.[0].replace('.', '-') ?? field}`;

/** The PDF in a new tab, at the page where an item was found. It is fetched once, however many pages are opened. */
function useOfferPdf(offer: Offer) {
  const { t } = usePrefs();
  const toast = useToast();
  const url = useRef<Promise<string> | null>(null);
  useEffect(() => () => void url.current?.then((u) => setTimeout(() => URL.revokeObjectURL(u), 60_000), () => undefined), []);
  return async (page?: number) => {
    const version = offer.versions[0];
    // Opened within the click, otherwise the browser blocks it.
    const tab = window.open('', '_blank');
    try {
      if (!tab) return await downloadOffer(offer, version);
      tab.opener = null;
      url.current ??= offerPdfUrl(offer, version);
      const file = await url.current;
      tab.location.href = page ? `${file}#page=${page}` : file;
    } catch (e) {
      url.current = null;
      tab?.close();
      toast.error(describeApiError(e, t('The file could not be opened.')));
    }
  };
}

/**
 * Step 2, check and send: the saved draft with everything that is missing or worth a second look. Edit turns the left
 * column into a form. Once it is sent, the same page only reads: the Project Manager accepts on it (step 3), and it stays
 * with the project made from it. `inProject`: shown on that project itself.
 */
export function OfferReview({ recordId, offer, draft, inProject = false }: { recordId: string; offer: Offer; draft: OfferDraftContent; inProject?: boolean }) {
  const [editing, setEditing] = useState<'project' | 'plan' | null>(null);
  /** The Edit button gets the focus back. */
  const back = useRef<string | null>(null);
  const editButton = (section: 'project' | 'plan') => offer.can_edit && <button type="button" className="btn secondary" id={`offer-edit-${section}-button`} aria-label={t(section === 'project' ? 'Edit the project details' : 'Edit the plan')} onClick={() => setEditing(section)}>{t('Edit')}</button>;
  const closed = () => {
    back.current = `offer-edit-${editing}-button`;
    setEditing(null);
  };
  useEffect(() => {
    if (editing || !back.current) return;
    document.getElementById(back.current)?.focus();
    back.current = null;
  }, [editing]);
  const { t, lang } = usePrefs();
  const openPdf = useOfferPdf(offer);
  const check = offer.send_check;
  const found: Found[] = [...(check?.issues ?? offer.accept_issues ?? []).map((i) => ({ ...i, warning: false })), ...(check?.warnings ?? []).map((i) => ({ ...i, warning: true }))];
  const of = (field: string) => found.filter((f) => f.field === field || f.field.startsWith(`${field}.`));
  const { client_organisation: client, account_manager: am, suggested_account_manager: suggested, project_manager: pm } = offer.assignment ?? {};
  const version = offer.versions[0];
  const accepted = offer.status === 'accepted';
  const later = accepted || offer.status === 'sent';
  const sentOn = later && version?.sent_at ? date(version.sent_at, lang) : null;
  const toAccept = offer.status === 'sent' && (offer.can_accept || !!offer.accept_issues?.length);
  const sending = (
    <dl className="pp-dl">
      {!toAccept && pm && <Row id="sent-to" label={t('Sent to')}>{pm.name}</Row>}
      <Row id="sent-by" label={t('Sent by')}>{version?.sent_by?.name ?? '-'}</Row>
      <Row id="sent-on" label={t('Sent on')}>{sentOn ?? '-'}</Row>
    </dl>
  );
  const absent = <span className="offer-absent">{t('Not in the offer')}</span>;
  const { start_date: start, end_date: end } = draft;
  const days = start && end ? dayNumber(end) - dayNumber(start) : -1;

  const page = (n: number | null, name: string) =>
    n ? <button type="button" className="pp-link offer-page" aria-label={t('Page {n} of the PDF: {name}', { n, name })} onClick={() => void openPdf(n)}>{t('p. {n}', { n })}</button>
      : <span className="offer-absent">{t('No page')}</span>;

  const inPhase = draft.milestones.map((m) => (m.phase ? draft.phases.findIndex((p) => lower(p.name) === lower(m.phase)) : -1));
  const marks = (phase: number) => draft.milestones.filter((_, i) => inPhase[i] === phase).map((m) => ({ title: m.title, due: m.due_date }));
  const loose = marks(-1);
  const lanes: GanttLane[] = draft.phases.map((p, i) => {
    const backwards = !!p.start_date && !!p.end_date && p.end_date < p.start_date;
    const from = p.start_date && date(p.start_date, lang);
    const to = p.end_date && date(p.end_date, lang);
    return {
      key: `p${i}`, name: p.name, start: p.start_date, end: p.end_date, milestones: marks(i),
      gap: backwards || !from || !to ? t(from || to ? 'Can’t be drawn: check the dates' : 'No dates in the offer') : undefined,
      head: (
        <div id={`offer-phases-${i}`} tabIndex={-1}>
          <strong>{p.name}</strong>
          {p.description && <span>{p.description}</span>}
          <span>{(from || to) && <>{from ?? '?'} – {to ?? '?'} · </>}{page(p.page, p.name)}</span>
          <Flags found={of(`phases.${i}`)} />
        </div>
      ),
    };
  });
  if (loose.length) lanes.push({ key: 'loose', name: t('Milestones without a phase'), start: null, end: null, milestones: loose, head: <strong>{t('Milestones without a phase')}</strong> });

  return (
    <>
      <p className="pp-note offer-banner">
        {accepted ? t('This offer was accepted and can’t be changed. Changes to scope or dates go through a change request.')
          : toAccept ? t('This offer can’t be changed. Changes to scope or dates go through a change request.')
          : later ? t('This offer was sent to {name} on {date} and can’t be changed. Changes to scope or dates go through a change request.', { name: pm?.name ?? t('the Project Manager'), date: sentOn ?? '-' })
          : <><strong>{t('Check what AI found.')}</strong> {t('Page numbers show where each item came from.')}{offer.can_edit && <> {t('You can edit anything before you send it.')}</>}</>}
      </p>
      <div className="offer-review">
        {editing ? <OfferEditForm recordId={recordId} offer={offer} draft={draft} section={editing} page={page} onClose={closed} /> : <div className="offer-main">
          <section className="pp-card" aria-labelledby="offer-project">
            <div className="offer-head"><div>
              <p className="offer-kicker is-quiet">{t('Project')}</p>
              <h2 id="offer-project"><span id="offer-project_name" tabIndex={-1}>{draft.project_name}<Flags found={of('project_name')} /></span></h2>
              <p className="offer-text">{draft.summary ?? <span className="offer-absent">{t('No summary in the offer')}</span>}</p>
            </div>{editButton('project')}</div>
            <dl className="pp-dl">
              <Row id="client" label={t('Client')}>{draft.client} <Flags found={of('client')} /></Row>
              {offer.assignment && <><Row id="client_organisation_id" label={t('Client organisation')}>{client?.name ?? <span className="offer-absent">{t('No existing client selected')}</span>} <Flags found={of('client_organisation_id')} /></Row>
              <Row id="account_manager_id" label={t('Account Manager')}>{am?.name} <Flags found={of('account_manager_id')} />{!am && !of('account_manager_id').length && <span className="offer-absent">{t('Not assigned')}</span>}{suggested && <small> · {t('Suggested: {name}, the client’s Account Manager.', { name: suggested.name })}</small>}</Row></>}
              <Row id="end_date" label={t('Start and end')}>
                {start || end ? <span>{start ? date(start, lang) : t('No start in the offer')} – {end ? date(end, lang) : t('No end in the offer')}{days >= 0 && <small> · {t(days === 1 ? '1 day' : '{n} days', { n: days })}</small>}</span> : absent}
                {' '}<Flags found={[...of('start_date'), ...of('end_date')]} />
              </Row>
              <Row id="description" label={t('Description')}><span>{draft.description ?? absent}</span> <Flags found={of('description')} /></Row>
            </dl>
          </section>

          <section className="pp-card" aria-labelledby="offer-plan">
            <div className="offer-head"><div>
              <p className="offer-kicker is-quiet">{t('Plan from the offer')}</p>
              <h2 id="offer-plan">{t(draft.phases.length === 1 ? '1 phase' : '{n} phases', { n: draft.phases.length })} · {t(draft.milestones.length === 1 ? '1 milestone' : '{n} milestones', { n: draft.milestones.length })}</h2>
            </div>{editButton('plan')}</div>
            {lanes.length === 0 ? <p className="offer-text">{t(later ? 'There are no phases or milestones in this offer.' : 'There are no phases or milestones in this offer. It can be sent without them.')}</p> : <OfferGantt lanes={lanes} range={[start, days >= 0 ? end : null]} />}
            {draft.milestones.length > 0 && (
              <table className="offer-table">
                <thead><tr><th scope="col">{t('Milestone')}</th><th scope="col">{t('Due')}</th><th scope="col">{t('Acceptance criterion')}</th><th scope="col">{t('Page')}</th></tr></thead>
                <tbody>
                  {draft.milestones.map((m, i) => {
                    const flags = of(`milestones.${i}`);
                    return (
                      <tr key={i} id={`offer-milestones-${i}`} tabIndex={-1}>
                        <th scope="row">{m.title}<small>{draft.phases[inPhase[i]]?.name ?? m.phase ?? t('No phase')}</small><Flags found={flags.filter((f) => f.field.endsWith('.phase'))} /></th>
                        <td className="offer-due">{m.due_date && date(m.due_date, lang)}<Flags found={flags.filter((f) => f.field.endsWith('.due_date'))} /></td>
                        <td>{m.deliverable ?? absent}</td>
                        <td>{page(m.page, m.title)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </section>
        </div>}

        {check && <Check recordId={recordId} offer={offer} draft={draft} found={found} editing={!!editing} />}
        {toAccept ? (
          <OfferAccept recordId={recordId} offer={offer} draft={draft}>
            {found.length > 0 && <div className="offer-issues"><h3>{t('The project can’t be created yet')}</h3><IssueList offer={offer} draft={draft} items={found} /></div>}
            {sending}
          </OfferAccept>
        ) : later && (
          <section className="pp-card offer-check" aria-labelledby="offer-sent">
            <h2 id="offer-sent">{t(accepted ? 'Accepted · project created' : 'With Project Manager')}</h2>
            {accepted && !inProject && <OfferProject offer={offer} draft={draft} />}
            {sending}
          </section>
        )}

        <div className="offer-side">
          {!editing && <section className="pp-card" aria-labelledby="offer-contacts">
            <h3 id="offer-contacts">{t('Client contacts')}</h3>
            {draft.client_contacts.length === 0 ? <p className="offer-absent">{t('No client contacts in the offer')}</p> : (
              <ul className="offer-people">
                {draft.client_contacts.map((c, i) => <li key={i}><i aria-hidden="true">{initials(c.name)}</i><span><strong>{c.name}</strong><small>{c.role ?? t('No role in the offer')}</small></span></li>)}
              </ul>
            )}
          </section>}
          {version && (
            <section className="pp-card offer-source" aria-labelledby="offer-source">
              <h3 id="offer-source">{t('Source')}</h3>
              <div>
                <strong>{version.file_name}</strong>
                <p>{date(version.created_at, lang)} · {version.created_by.name} · {t('read by AI')}</p>
                {version.edited_by && <p>{t('Edited by {name}', { name: version.edited_by.name })}</p>}
                {!!offer.reading?.pages_without_text?.length && <p>{t('Only pictures, not read: pages {pages}', { pages: offer.reading.pages_without_text.join(', ') })}</p>}
              </div>
              <button type="button" className="pp-link" onClick={() => void openPdf()}>{t('Open the PDF')}</button>
            </section>
          )}
        </div>
      </div>
    </>
  );
}

function Row({ id, label, children }: { id: string; label: string; children: ReactNode }) {
  return <div><dt>{label}</dt><dd id={`offer-${id}`} tabIndex={-1}>{children}</dd></div>;
}

/** The same message once, with every row it is about. Each entry leads to its place. */
function IssueList({ offer, draft, items, editing = false }: { offer: Offer; draft: OfferDraftContent; items: Found[]; editing?: boolean }) {
  const { t } = usePrefs();
  const text = useIssueText(offer, draft);
  const where = (field: string) => {
    const [list, i] = field.split('.');
    return list === 'phases' ? draft.phases[Number(i)]?.name : list === 'milestones' ? draft.milestones[Number(i)]?.title : undefined;
  };
  const go = (field: string) => {
    const target = document.getElementById(anchor(field === 'start_date' && !editing ? 'end_date' : field));
    target?.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    target?.focus({ preventScroll: true });
  };
  const grouped = new Map<string, Map<string, string>>();
  for (const f of items) {
    const rows = grouped.get(text(f)) ?? new Map<string, string>();
    if (!rows.has(anchor(f.field))) rows.set(anchor(f.field), f.field);
    grouped.set(text(f), rows);
  }
  return (
    <ul>
      {[...grouped].map(([message, rows]) => (
        <li key={message}>
          {message}
          <span>{[...rows.values()].map((field) => <button key={field} type="button" className="pp-link" onClick={() => go(field)}>{where(field) ?? t('Go to field')}</button>)}</span>
        </li>
      ))}
    </ul>
  );
}

/** What keeps the offer from being sent, apart from what is only worth a look. */
function Check({ recordId, offer, draft, found, editing }: { recordId: string; offer: Offer; draft: OfferDraftContent; found: Found[]; editing: boolean }) {
  const { t } = usePrefs();
  const list = (items: Found[]) => <IssueList offer={offer} draft={draft} items={items} editing={editing} />;
  const issues = found.filter((f) => !f.warning);
  const warnings = found.filter((f) => f.warning);
  return (
    <section className="pp-card offer-check" aria-labelledby="offer-check">
      <div>
        <p className="offer-kicker">{t('Step 2')}</p>
        <h2 id="offer-check">{t(offer.can_edit ? 'Send to the Project Manager' : issues.length ? 'Not ready to send' : 'Everything needed is there')}</h2>
      </div>
      {issues.length > 0 && <div className="offer-issues"><h3>{t('Has to be completed')}</h3>{list(issues)}</div>}
      {warnings.length > 0 && <div className="offer-issues is-warning"><h3>{t('Worth checking')}</h3><p>{t('The offer can be sent all the same.')}</p>{list(warnings)}</div>}
      {offer.can_edit && <OfferSend recordId={recordId} offer={offer} editing={editing} />}
    </section>
  );
}
