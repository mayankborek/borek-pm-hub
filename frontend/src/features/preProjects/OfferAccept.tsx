import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { useProject } from '@/features/projects/projectsApi';
import { ApiError } from '@/shared/api/client';
import { translate } from '@/shared/prefs/translate';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { codeOf, offerProblem } from './offerTexts';
import { useAccepting, useOfferMutations, usePreProjectOffer, type CreatedProject, type Offer, type OfferDraftContent, type OfferIssue } from './preProjectsApi';
import './offerReview.css';

/** What the server refuses for good, or answers with another state of the page: said in passing, the page shows the rest. */
const GONE: Record<string, string> = {
  OFFER_NOT_SENT: 'This offer is not waiting for you any more. The page shows its current status.',
  FORBIDDEN: 'You can’t accept this offer any more.',
  NOT_FOUND: 'You can’t accept this offer any more.',
};
/** What stays next to the button. */
const PROBLEMS: Record<string, string> = {
  VERSION_CONFLICT: 'This offer has changed in the meantime. The page shows its current content. Check it, then accept it.',
  OFFER_OUTDATED: 'The project can’t be created: the client or a team member is not active any more. An Administrator has to activate them again.',
  DUPLICATE_CODE: 'Another project was created at the same moment. Nothing was created from this offer. Try again.',
  OFFER_NOT_READY: 'The offer is not complete, so the project can’t be created from it.',
};
const SLOW_AFTER = 10_000;

const counted = (n: number, one: string, many: string) => translate(n === 1 ? one : many, { n });
/** "5 phases, 1 milestone and 2 client contacts" */
const contents = (phases: number, milestones: number, contacts: number) =>
  translate('{phases}, {milestones} and {contacts}', {
    phases: counted(phases, '1 phase', '{n} phases'), milestones: counted(milestones, '1 milestone', '{n} milestones'), contacts: counted(contacts, '1 client contact', '{n} client contacts'),
  });

/**
 * What the new project gets, in the lines of CR 1. The server creates all of it in one transaction and says nothing in
 * between, so the lines wait together and are ticked together, once it has answered (`made`).
 */
function Progress({ made, phases, milestones, contacts }: { made: boolean; phases: number; milestones: number; contacts: number }) {
  const { t } = usePrefs();
  const lines: { label: string; none?: string; skipped?: boolean }[] = [
    { label: 'Project with name, client and dates' },
    { label: 'Phases', ...(!phases && { none: 'None in this offer', skipped: true }) },
    { label: 'Milestones with acceptance', ...(!milestones && { none: 'None in this offer', skipped: true }) },
    { label: 'Project Manager and client contacts', ...(!contacts && { none: 'No client contacts in the offer' }) },
  ];
  return (
    <ul className="offer-progress">
      {lines.map(({ label, none, skipped }) => (
        <li key={label} className={skipped ? 'is-skipped' : made ? 'is-done' : undefined}>
          <i aria-hidden="true">{skipped ? '–' : made ? '✓' : ''}</i>
          <span>{t(label)}{none && <small>{t(none)}</small>}{!skipped && <span className="offer-sr">: {t(made ? 'Done' : 'Pending')}</span>}</span>
        </li>
      ))}
    </ul>
  );
}

/** Step 3: the Project Manager accepts, which creates the project. One click, nothing to type (CR 1). `children`: what stands in the way. */
export function OfferAccept({ recordId, offer, draft, children }: { recordId: string; offer: Offer; draft: OfferDraftContent; children?: ReactNode }) {
  const { t } = usePrefs();
  const toast = useToast();
  const navigate = useNavigate();
  const { accept } = useOfferMutations(recordId);
  const page = usePreProjectOffer(recordId);
  const pending = useAccepting(recordId); // also when the page was left and opened again meanwhile
  const made = accept.data; // the answer: from here on the new project is opened
  const busy = pending || !!made;
  const clicked = useRef(false);
  const [slow, setSlow] = useState(false);
  const [failed, setFailed] = useState<{ at: number; text: string | null } | null>(null);
  // After a failure nothing is accepted before the server has said again how things are.
  const known = !failed || page.dataUpdatedAt >= failed.at;
  const unreachable = !known && (page.isError || page.fetchStatus === 'paused') && page.fetchStatus !== 'fetching';
  useEffect(() => {
    if (!pending) return setSlow(false);
    const timer = setTimeout(() => setSlow(true), SLOW_AFTER);
    return () => clearTimeout(timer);
  }, [pending]);

  const submit = () => {
    if (clicked.current || busy || !known || !offer.can_accept) return;
    clicked.current = true;
    setFailed(null);
    accept.mutate(offer.version, {
      // The Project Manager lands on the new project, which says what was created.
      onSuccess: (created) => navigate(paths.project(created.project_id), { state: { offerAccepted: { ...created, name: draft.project_name, account_manager: offer.assignment?.account_manager?.name, client: offer.assignment?.client_organisation?.name ?? draft.client } satisfies Accepted } }),
      onError: (err) => {
        const code = codeOf(err) ?? '';
        if (code === 'ALREADY_CREATED') return toast.info(t('The project was already created from this offer.'));
        if (GONE[code]) toast.error(t(GONE[code]));
        // Without a proper answer nobody knows whether the project was created.
        const uncertain = !(err instanceof ApiError) || err.status >= 500;
        setFailed({ at: Date.now(), text: uncertain ? null : GONE[code] ? t(GONE[code]) : offerProblem(err, PROBLEMS, 'The project could not be created. Try again.') });
      },
      onSettled: () => { clicked.current = false; },
    });
  };

  const empty = !draft.phases.length && !draft.milestones.length;
  const what = empty ? counted(draft.client_contacts.length, '1 client contact', '{n} client contacts') : contents(draft.phases.length, draft.milestones.length, draft.client_contacts.length);
  return (
    <section className="pp-card offer-check" aria-labelledby="offer-accept" aria-busy={busy}>
      <div>
        <p className="offer-kicker">{t(busy ? 'Offer accepted · creating the project' : 'Step 3 · your turn')}</p>
        <h2 id="offer-accept">{t('Accept and create the project')}</h2>
      </div>
      {!busy && <p className="offer-text">
        {t('When you accept, the project is created with everything on this page: {what}. Nothing to type.', { what })}
        {empty && <> {t('There are no phases or milestones in this offer.')}</>}
      </p>}
      <div role="status">
        {busy && <Progress made={!!made} phases={made?.phases ?? draft.phases.length} milestones={made?.milestones ?? draft.milestones.length} contacts={made?.stakeholders ?? draft.client_contacts.length} />}
      </div>
      {children}
      <div className="offer-send">
        <button type="button" className="btn" disabled={!offer.can_accept || busy || !known} onClick={submit}>{busy && <i className="rep-spin" aria-hidden="true" />}{t(busy ? 'Creating the project…' : 'Accept and create project')}</button>
        <div role="status">
          {busy ? (
            slow && <p className="pp-muted">{t('This takes longer than usual. You don’t have to click again.')}</p>
          ) : failed && !known ? (
            <p className="pp-muted">
              {failed.text ?? t('There was no clear answer from the server.')}{' '}
              {unreachable ? <>{t('The offer could not be loaded again.')} <button type="button" className="pp-link" onClick={() => void page.refetch()}>{t('Check again')}</button></> : t('Checking the offer…')}
            </p>
          ) : failed ? (
            <p className="pp-error">{failed.text ?? t('The project has not been created yet. You can try again; it is only created once.')}</p>
          ) : null}
        </div>
      </div>
    </section>
  );
}

/** The project made from an accepted offer. Not everyone who sees the offer sees the project: the server decides. */
export function OfferProject({ offer, draft }: { offer: Offer; draft: OfferDraftContent }) {
  const { t } = usePrefs();
  const role = useAuth().user?.role;
  const id = offer.project_id ?? '';
  const project = useProject(role === 'admin' ? '' : id);
  const to = role === 'manager' ? paths.managerProject(id) : role === 'account_manager' ? paths.amProject(id) : paths.project(id);
  const status = project.error instanceof ApiError ? project.error.status : 0;
  return (
    <>
      <dl className="pp-dl">
        <div><dt>{t('Project')}</dt><dd>{project.data?.name ?? draft.project_name}</dd></div>
        {project.data && <div><dt>{t('Project code')}</dt><dd>{project.data.code}</dd></div>}
      </dl>
      {project.data ? <Link className="btn" to={to}>{t('Open project')}</Link>
        : project.isError && (status === 403 || status === 404) ? <p className="pp-muted">{t('You don’t have access to this project.')}</p>
        : project.isError && <p className="pp-muted">{t('The project could not be loaded.')} <button type="button" className="pp-link" onClick={() => void project.refetch()}>{t('Try again')}</button></p>}
    </>
  );
}

type Accepted = CreatedProject & { name: string | null; account_manager?: string; client: string | null };

/** On the Overview of the new project, right after accepting: what was created and what comes next (CR 1). */
export function OfferAcceptedBanner({ projectId }: { projectId: string }) {
  const { t } = usePrefs();
  const navigate = useNavigate();
  const made = (useLocation().state as { offerAccepted?: Accepted } | null)?.offerAccepted;
  if (made?.project_id !== projectId) return null;
  const warning = ({ issue, message }: OfferIssue) =>
    issue === 'not_their_client' && made.account_manager && made.client ? t('{name} is not an Account Manager of “{client}” and will not see the project. This is changed on the client.', { name: made.account_manager, client: made.client }) : t(message);
  return (
    <section className="offer-done" role="status">
      <div>
        <p className="offer-kicker">{t('Accepted · project created')}</p>
        <h2>{[made.name, made.code].filter(Boolean).join(' · ')}</h2>
        <p>
          {t('Offer accepted and project created: {what}.', { what: contents(made.phases, made.milestones, made.stakeholders) })}{' '}
          {t(made.milestones ? 'Next: add the team and split the first milestone into tasks.' : 'Next: add the team and the first tasks.')}
        </p>
        {made.warnings.map((w) => <p key={w.message} className="offer-done-warning">{warning(w)}</p>)}
      </div>
      <Link className="btn" to={paths.projectMilestones(projectId)}>{t('See the plan')}</Link>
      <button type="button" className="offer-done-close" aria-label={t('Dismiss')} onClick={() => navigate('.', { replace: true, state: null })}>×</button>
    </section>
  );
}
