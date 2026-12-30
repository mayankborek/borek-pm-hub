import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { STATUS as CR_STATUS } from '@/features/changeRequests/ProjectChangeRequestsPage';
import { formatDate } from '@/features/projects/projectUi';
import { useTaskLink } from '@/features/tasks/taskLink';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Pill, type Tone } from '@/shared/ui/Pill';
import { BLOCKER_STATUS } from './ClientTeamSection';
import { ReportLink } from './ProjectName';
import { useRoadmapDetail, type RoadmapChange, type RoadmapDetail, type RoadmapIssue, type RoadmapMilestone } from './portfolioHealthApi';

export const PHASE_STATUS: Record<string, string> = { not_started: 'Not started', in_progress: 'In progress', completed: 'Completed' };
const MILESTONE_STATUS: Record<string, { label: string; tone: Tone }> = {
  done: { label: 'Reached', tone: 'track' },
  late: { label: 'Overdue', tone: 'overdue' },
  revised: { label: 'Revised', tone: 'risk' },
  at_risk: { label: 'At risk', tone: 'risk' },
  in_progress: { label: 'In progress', tone: 'progress' },
  planned: { label: 'Planned', tone: 'neutral' },
};
const ISSUE_STATUS: Record<RoadmapIssue['status'], string> = { open: 'Open', in_progress: 'In progress', resolved: 'Resolved', closed: 'Closed' };
const PRIORITY: Record<string, string> = { highest: 'Highest', high: 'High', medium: 'Medium', low: 'Low', lowest: 'Lowest' };

/** Where each kind of record opens for the signed-in role. Account Managers have no task page, and only PMs a milestone page; an issue is listed on the project's health report. */
export function useRecordLinks(projectId: string) {
  const role = useAuth().user?.role;
  const taskLink = useTaskLink();
  if (role === 'manager')
    return { task: taskLink, milestone: () => paths.managerProject(projectId), change: (id: string) => paths.managerChangeRequest(projectId, id), issues: `${paths.managerPortfolioHealth}/${projectId}` };
  if (role === 'account_manager')
    return { task: () => ({ to: paths.amBacklog(projectId) }), milestone: () => paths.amProject(projectId), change: (id: string) => paths.amChangeRequest(projectId, id), issues: `${paths.amPortfolioHealth}/${projectId}` };
  return { task: taskLink, milestone: (id: string) => `${paths.projectMilestones(projectId)}?milestone=${id}`, change: (id: string) => paths.projectChangeRequest(projectId, id), issues: `${paths.portfolioHealth}/${projectId}` };
}
type Links = ReturnType<typeof useRecordLinks>;

/** An opened row of the Project Roadmap: phases with their milestones, what comes up, what blocks and the change requests. */
export function RoadmapDetails({ projectId }: { projectId: string }) {
  const { t } = usePrefs();
  const detail = useRoadmapDetail(projectId);
  const links = useRecordLinks(projectId);
  const d = detail.data;

  if (!d)
    return detail.isError ? (
      <p className="ph-sub" role="alert">
        {t('Could not load the details.')} <button type="button" className="ph-edit" onClick={() => void detail.refetch()}>{t('Try again')}</button>
      </p>
    ) : (
      <p className="ph-sub" aria-live="polite">{t('Loading…')}</p>
    );

  return (
    <div className="rm-details">
      <p className="wide rm-report"><ReportLink id={projectId} /></p>
      <Block title="Phases and milestones" wide>
        <Plan detail={d} links={links} />
      </Block>
      <Block title="Upcoming deliverables">
        {d.upcoming.length === 0 ? (
          <Empty text={d.phases.length + d.unphased_milestones.length > 0 ? 'No open milestones.' : 'No milestones planned yet.'} />
        ) : (
          <ol className="rm-items">
            {d.upcoming.map((m) => (
              <li key={m.id}>
                <span className={`rm-when${m.overdue ? ' late' : ''}`}>{formatDate(m.due_date)}</span>
                <Link to={links.milestone(m.id)}>{m.deliverable || m.name}</Link>
                <small>
                  {m.overdue && <b className="late">{t('Overdue')}, </b>}
                  {[m.deliverable ? m.name : null, m.phase_name ?? t('Not in a phase'), share(m, t), m.owner?.name ?? t('No one responsible yet')].filter(Boolean).join(', ')}
                </small>
              </li>
            ))}
          </ol>
        )}
      </Block>
      <Blockers detail={d} links={links} />
      <Block title="Change requests">
        {!d.changes_in_review || !d.changes_declined ? (
          <Empty text="You can’t see change requests in this project." />
        ) : (
          <>
            <Changes title="Under review" items={d.changes_in_review} links={links} empty="Nothing is waiting for a decision." />
            <Changes title="Declined" items={d.changes_declined} links={links} empty="No declined change requests." />
          </>
        )}
      </Block>
    </div>
  );
}

function Block({ title, wide, children }: { title: string; wide?: boolean; children: ReactNode }) {
  const { t } = usePrefs();
  return (
    <section className={wide ? 'wide' : undefined}>
      <h3>{t(title)}</h3>
      {children}
    </section>
  );
}

function Empty({ text }: { text: string }) {
  const { t } = usePrefs();
  return <p className="rm-empty">{t(text)}</p>;
}

type T = ReturnType<typeof usePrefs>['t'];
interface Counted {
  progress: number | null;
  tasks_done: number;
  tasks_total: number;
}
/** The server's percentage with the counts behind it; nothing to measure without tasks. */
const share = (x: Counted, t: T) => (x.progress === null ? t('No tasks yet') : `${x.progress}%, ${t('{a} of {b} tasks', { a: x.tasks_done, b: x.tasks_total })}`);

function Share({ of }: { of: Counted }) {
  const { t } = usePrefs();
  return (
    <span className="rm-share">
      {of.progress !== null && <span className="rm-minibar" aria-hidden="true"><i style={{ width: `${of.progress}%` }} /></span>}
      <span>{share(of, t)}</span>
    </span>
  );
}

function Plan({ detail, links }: { detail: RoadmapDetail; links: Links }) {
  const { t } = usePrefs();
  const { phases, unphased_milestones: loose } = detail;
  if (phases.length + loose.length === 0) return <Empty text="No phases or milestones yet." />;
  return (
    <ul className="rm-phases">
      {phases.map((p) => (
        <li key={p.id}>
          <div className="rm-prow head">
            <strong>{p.name}</strong>
            <span className={p.is_late ? 'late' : undefined}>{t(PHASE_STATUS[p.status])}{p.is_late && `, ${t('running late')}`}</span>
            <span>{formatDate(p.start_date)} – {formatDate(p.end_date)}</span>
            <Share of={p} />
          </div>
          {p.milestones.length > 0 ? <Milestones items={p.milestones} links={links} /> : <Empty text="No milestones in this phase." />}
        </li>
      ))}
      {loose.length > 0 && (
        <li>
          <div className="rm-prow head"><strong>{t('Not in a phase')}</strong></div>
          <Milestones items={loose} links={links} />
        </li>
      )}
    </ul>
  );
}

function Milestones({ items, links }: { items: RoadmapMilestone[]; links: Links }) {
  const { t } = usePrefs();
  return (
    <ul>
      {items.map((m) => (
        <li key={m.id} className="rm-prow">
          <span className="rm-mname">
            <i className={`rm-diamond ${m.marker}`} aria-hidden="true" />
            <Link to={links.milestone(m.id)}>{m.name}</Link>
          </span>
          <span><Pill tone={MILESTONE_STATUS[m.state].tone}>{MILESTONE_STATUS[m.state].label}</Pill></span>
          <span className={m.overdue ? 'late' : undefined}>{t('Due {date}', { date: formatDate(m.due_date) })}</span>
          <span>
            <Share of={m} />
            {!!m.blocked_tasks && <b className="late">{t('{n} blocked', { n: m.blocked_tasks })}</b>}
          </span>
        </li>
      ))}
    </ul>
  );
}

function Blockers({ detail: d, links }: { detail: RoadmapDetail; links: Links }) {
  const { t } = usePrefs();
  const board = d.team_status;
  const hidden = d.signals.blocked_tasks !== null && d.blocked_tasks ? d.signals.blocked_tasks - d.blocked_tasks.length : 0;
  return (
    <Block title="Blockers">
      {(board.status === 'blocker' || board.status === 'to_discuss') && (
        <p className="rm-board">{t('Team status')}
          <Pill tone={BLOCKER_STATUS[board.status].tone}>{BLOCKER_STATUS[board.status].label}</Pill>
          <span>{board.note || t('The PM marked the team status this way, without a note.')}</span>
        </p>
      )}
      <h4>{t('Blocked tasks')}</h4>
      {!d.blocked_tasks ? (
        <Empty text="You can’t see tasks in this project." />
      ) : d.blocked_tasks.length === 0 ? (
        <Empty text="No blocked tasks." />
      ) : (
        <ul className="rm-items task">
          {d.blocked_tasks.map((task) => (
            <li key={task.id}>
              <Link {...links.task(task.id)}>{task.title}</Link>
              <small>{[task.key, task.assignee?.name ?? t('Unassigned'), task.blocked_reason || t('No reason given')].join(', ')}</small>
            </li>
          ))}
        </ul>
      )}
      {hidden > 0 && <Empty text={t('{n} more blocked tasks', { n: hidden })} />}
      <h4>{t('Team issues')}</h4>
      {!d.team_issues ? (
        <Empty text="You can’t see issues in this project." />
      ) : d.team_issues.length === 0 ? (
        <Empty text="No open team issues." />
      ) : (
        <ul className="rm-items issue">
          {d.team_issues.map((i) => (
            <li key={i.id}>
              <Link to={links.issues}>{i.title}</Link>
              <small>
                {i.overdue && <b className="late">{t('Overdue')}, </b>}
                {[i.code, t(ISSUE_STATUS[i.status]), i.priority ? t('Priority: {p}', { p: t(PRIORITY[i.priority]) }) : null, i.owner?.name ?? t('No one responsible yet'), i.due_date ? t('Due {date}', { date: formatDate(i.due_date) }) : null].filter(Boolean).join(', ')}
              </small>
            </li>
          ))}
        </ul>
      )}
    </Block>
  );
}

function Changes({ title, items, links, empty }: { title: string; items: RoadmapChange[]; links: Links; empty: string }) {
  const { t } = usePrefs();
  return (
    <>
      <h4>{t(title)}</h4>
      {items.length === 0 ? (
        <Empty text={empty} />
      ) : (
        <ul className={`rm-items ${title === 'Declined' ? 'declined' : 'change'}`}>
          {items.map((c) => (
            <li key={c.id}>
              <Link to={links.change(c.id)}>{c.title}</Link>
              <Pill tone={CR_STATUS[c.status].tone}>{CR_STATUS[c.status].label}</Pill>
              <small>
                {[c.code, formatDate(c.since.slice(0, 10)), t(c.decided_by ? 'Decided by {name}' : 'Submitted by {name}', { name: (c.decided_by ?? c.submitted_by).name })].join(', ')}
                {c.status === 'declined' && c.decision_note && <span className="rm-note">{c.decision_note}</span>}
              </small>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
