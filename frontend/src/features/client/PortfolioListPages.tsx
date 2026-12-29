import { useEffect } from 'react';
import { useQueries, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { MILESTONE_CHIP, PortfolioList } from '@/features/dashboard/PortfolioList';
import { clientRequirementsQuery } from '@/features/requirements/requirementsApi';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { FilterSelect } from '@/shared/ui/FilterSelect';
import { useUrlFilter } from '@/shared/useUrlFilter';
import { UPCOMING_DAYS, sharedReports, upcomingMilestones, useClientPortal } from './clientPortalApi';
import { longDate } from './format';
import { MILESTONE_BADGE } from './labels';
import { KIND_LABEL, useSharedReportsOf } from './reportsApi';
import { RequirementAnswer } from './RequirementAnswer';
import { ErrorCard, LoadingCard, PortalPending } from './ui';

/** The lists behind the number cards of the client dashboard. Each uses the data its card counts. */

/** Reports of all the client's projects, newest first: the published status reports and the ones shared with the client. */
export function ClientAllReportsPage() {
  const { t, lang } = usePrefs();
  const portal = useClientPortal();
  const projects = portal.data?.projects ?? [];
  const shared = useSharedReportsOf(projects.map((p) => p.id));
  if (!portal.data) return <PortalPending query={portal} />;
  if (shared.isError) return <ErrorCard onRetry={shared.refetch} />;
  if (shared.isPending) return <LoadingCard />;

  const reports = [
    ...sharedReports(projects).map(({ p, r }) => ({ p, id: r.id, title: r.title, type: KIND_LABEL.project_status, by: p.publishedBy?.name, on: r.publishedAt })),
    ...projects.flatMap((p, i) => shared.byProject[i].map((r) => ({ p, id: r.id, title: r.title, type: KIND_LABEL[r.kind], by: r.prepared_by, on: r.shared_at ?? '' }))),
  ].sort((a, b) => b.on.localeCompare(a.on));
  return (
    <PortfolioList
      title="Shared reports"
      projectPath={paths.clientProject}
      search="Search reports"
      columns={['Report', 'Type', 'Shared by', 'Shared on']}
      statusFilter={['Filter by type', 'All types']}
      empty="No reports have been shared yet"
      noMatch="No reports match"
      footer="Showing {from}–{to} of {total} reports"
      rows={reports.map((r) => ({
        id: r.id,
        to: paths.clientReport(r.p.id, r.id),
        name: r.title,
        project: r.p,
        status: r.type,
        statusLabel: r.type,
        cells: [t(r.type), r.by || '–', r.on ? longDate(lang, r.on.slice(0, 10)) : '–'],
      }))}
    />
  );
}

/** Milestones of all the client's projects. Opens on the ones the dashboard card counts; ?show=all lists every one. */
export function ClientAllMilestonesPage() {
  const { t, lang } = usePrefs();
  const query = useClientPortal();
  const [show, setShow] = useUrlFilter('show', ['all'] as const);
  if (!query.data) return <PortalPending query={query} />;
  const { projects, today } = query.data;
  const { soon } = upcomingMilestones(projects, today);
  const all = projects.flatMap((p) => p.milestones.map((m) => ({ p, m }))).sort((a, b) => a.m.dueDate.localeCompare(b.m.dueDate));
  const periods = [
    ['', t('Next {n} days', { n: UPCOMING_DAYS }), soon.length],
    ['all', 'All milestones', all.length],
  ] as const;
  return (
    <PortfolioList
      // The other filters list what is shown, so they start again.
      key={show}
      title="Milestones"
      projectPath={paths.clientProject}
      search="Search milestones"
      columns={['Milestone', 'Status', 'Due date']}
      extraFilter={all.length > 0 && <FilterSelect label="Filter milestones" options={periods} value={show} onChange={setShow} />}
      empty={all.length ? 'No milestones are due soon' : 'No milestones have been shared yet'}
      noMatch="No milestones match"
      footer="Showing {from}–{to} of {total} milestones"
      rows={(show ? all : soon).map(({ p, m }) => {
        const { label } = MILESTONE_BADGE[m.state];
        return {
          id: m.id,
          to: paths.clientMilestones(p.id),
          name: m.name,
          project: p,
          status: m.state,
          statusLabel: label,
          cells: [<span className={`workdesk-status${MILESTONE_CHIP[m.state] ?? ''}`}><i aria-hidden="true" />{t(label)}</span>, longDate(lang, m.dueDate)],
        };
      })}
    />
  );
}

/** What the "Awaiting your input" card counts: change requests to approve, then requirements whose current version waits for the client. */
export function ClientAwaitingInputPage() {
  const { t, lang } = usePrefs();
  // ?requirement= opens one requirement, so a notification can link to it.
  const [params, setParams] = useSearchParams();
  const openId = params.get('requirement');
  const portal = useClientPortal();
  const projects = portal.data?.projects ?? [];
  const approvals = projects.flatMap((p) => p.changeRequests.filter((c) => c.status === 'waiting_for_client').map((c) => ({ p, c })));
  const asked = projects.filter((p) => p.clientActions > approvals.filter((a) => a.p.id === p.id).length);
  const lists = useQueries({
    queries: asked.map((p) => clientRequirementsQuery(p.id)),
  });
  // A link to a requirement published a moment ago: the lists in memory may not know it yet.
  const qc = useQueryClient();
  useEffect(() => {
    if (!openId) return;
    void qc.invalidateQueries({ queryKey: ['client-portal'] });
    void qc.invalidateQueries({ queryKey: ['client-requirements'] });
  }, [openId, qc]);
  if (!portal.data) return <PortalPending query={portal} />;
  if (lists.some((l) => l.isError)) return <ErrorCard onRetry={() => lists.forEach((l) => l.isError && void l.refetch())} />;
  if (lists.some((l) => !l.data)) return <LoadingCard />;

  const requirements = asked.flatMap((p, i) => lists[i].data!.items.filter((r) => r.awaiting_your_answer).map((r) => ({ p, r })));
  const opened = requirements.find(({ r }) => r.id === openId);
  const chip = (label: string) => <span className="workdesk-status is-warn"><i aria-hidden="true" />{t(label)}</span>;
  return (
    <>
      {openId && !opened && !portal.isFetching && !lists.some((l) => l.isFetching) && <p className="crw-error cq-alert" role="alert">{t('This requirement is not waiting for your answer.')}</p>}
      <PortfolioList
        title="Awaiting your input"
        projectPath={paths.clientProject}
        search="Search by title or project"
        columns={['Title', 'Type', 'Status']}
        statusFilter={['Filter by type', 'All types']}
        empty="No input needed from you"
        noMatch="Nothing matches"
        footer="Showing {from}–{to} of {total} items"
        rows={[
          ...approvals.map(({ p, c }) => ({
            id: c.id,
            to: paths.clientChangeRequest(p.id, c.id),
            name: `${c.ref} · ${c.title}`,
            project: p,
            status: 'request',
            statusLabel: 'Change request',
            cells: [t('Change request'), chip('Your approval is needed')],
          })),
          ...requirements.map(({ p, r }) => ({
            id: r.id,
            to: paths.clientRequirement(r.id),
            name: `${r.code} · ${r.title}`,
            note: [r.current.published_by, longDate(lang, r.current.published_at.slice(0, 10))].filter(Boolean).join(' · '),
            project: p,
            status: 'requirement',
            statusLabel: 'Requirement',
            cells: [t('Requirement'), chip('Your answer is needed')],
          })),
        ]}
      />
      {opened && <RequirementAnswer key={`${opened.r.id}-${opened.r.current.number}`} projectId={opened.p.id} requirement={opened.r} onClose={() => setParams({}, { replace: true })} />}
    </>
  );
}
