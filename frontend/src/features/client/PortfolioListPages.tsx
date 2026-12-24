import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useQueries } from '@tanstack/react-query';
import { paths } from '@/app/routes';
import { api } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useUrlFilter } from '@/shared/useUrlFilter';
import { CountedList } from '@/features/dashboard/CountedList';
import { useManagerDashboard } from '@/features/manager/managerDashboardApi';
import { UPCOMING_DAYS, sharedReports, upcomingMilestones, useClientPortal } from './clientPortalApi';
import { paddedDate } from './format';
import { HEALTH_LABEL, MILESTONE_BADGE } from './labels';
import { usePortalPaths } from './portalPaths';
import { KIND_LABEL, useSharedReportsOf } from './reportsApi';
import type { MilestoneState } from './types';
import { ErrorCard, LoadingCard, PortalPending } from './ui';
import './clientScreens.css';

/** The lists behind the number cards of the Manager and client dashboards. Each uses the data its card counts. */

/** Every published status report, newest first. */
export function ManagerSharedReportsPage() {
  const { t, lang } = usePrefs();
  const query = useClientPortal();
  if (!query.data) return <PortalPending query={query} />;

  const reports = sharedReports(query.data.projects);
  return (
    <CountedList
      back={paths.managerHome}
      title="Shared reports"
      note={t('Published status reports, newest first.')}
      count={reports.length}
      empty="No reports have been shared yet"
      columns={['Report', 'Project', 'Project status', 'Published']}
      rows={reports.map(({ p, r }) => ({
        key: r.id,
        cells: [
          // The Reports tab holds the generated reports; published status reports have their own address.
          <Link className="ph-name" to={paths.managerStatusReport(p.id, r.id)}>{r.title}</Link>,
          <Link to={paths.managerProject(p.id)}>{p.name}</Link>,
          t(HEALTH_LABEL[r.health]),
          paddedDate(lang, r.publishedAt.slice(0, 10)),
        ],
      }))}
    />
  );
}

/** Reports of all the client's projects: what each project's Reports tab shows, in one list. */
export function ClientAllReportsPage() {
  const { t, lang } = usePrefs();
  const portal = useClientPortal();
  const projects = portal.data?.projects ?? [];
  const shared = useSharedReportsOf(projects.map((p) => p.id));
  if (!portal.data) return <PortalPending query={portal} />;
  if (shared.isError) return <ErrorCard onRetry={shared.refetch} />;
  if (shared.isPending) return <LoadingCard />;

  const rows = [
    ...sharedReports(projects).map(({ p, r }) => ({ p, id: r.id, title: r.title, type: 'Project status', by: p.publishedBy?.name, on: r.publishedAt })),
    ...projects.flatMap((p, i) => shared.byProject[i].map((r) => ({ p, id: r.id, title: r.title, type: KIND_LABEL[r.kind], by: r.prepared_by, on: r.shared_at ?? '' }))),
  ].sort((a, b) => b.on.localeCompare(a.on));
  return (
    <CountedList
      back={paths.clientHome}
      title="Reports"
      note={t('Reports shared with you, newest first.')}
      count={rows.length}
      empty="No reports have been shared yet"
      columns={['Report', 'Project', 'Type', 'Shared by', 'Shared']}
      rows={rows.map((r) => ({
        key: r.id,
        cells: [
          <Link className="ph-name" to={paths.clientReport(r.p.id, r.id)}>{r.title}</Link>,
          <Link to={paths.clientProject(r.p.id)}>{r.p.name}</Link>,
          t(r.type),
          r.by ?? '–',
          paddedDate(lang, r.on.slice(0, 10) || null),
        ],
      }))}
    />
  );
}

interface UpcomingRow {
  id: string;
  name: string;
  dueDate: string;
  state: MilestoneState;
  project: { id: string; name: string };
}

function MilestoneList({ rows, title, note, empty, filter }: { rows: UpcomingRow[]; title: string; note?: string; empty: string; filter?: ReactNode }) {
  const pp = usePortalPaths();
  const { t, lang } = usePrefs();
  return (
    <CountedList
      back={pp.home}
      title={title}
      note={note}
      filter={filter}
      count={rows.length}
      empty={empty}
      columns={['Milestone', 'Project', 'Status', 'Due date']}
      rows={rows.map((m) => ({
        key: m.id,
        cells: [
          <Link className="ph-name" to={pp.milestones(m.project.id)}>{m.name}</Link>,
          <Link to={pp.project(m.project.id)}>{m.project.name}</Link>,
          t(MILESTONE_BADGE[m.state].label),
          paddedDate(lang, m.dueDate),
        ],
      }))}
    />
  );
}

export function ManagerUpcomingMilestonesPage() {
  const { t } = usePrefs();
  const query = useManagerDashboard();
  if (!query.data) return <PortalPending query={query} />;
  return (
    <MilestoneList
      title="Upcoming milestones"
      note={t('Next {n} days', { n: UPCOMING_DAYS })}
      empty="No milestones are due soon"
      rows={query.data.upcoming_milestones.map((m) => ({ id: m.id, name: m.name, dueDate: m.due_date, state: m.state, project: m.project }))}
    />
  );
}

/** Milestones of all the client's projects. Opens on the ones the dashboard card counts; ?show=all lists every one. */
export function ClientAllMilestonesPage() {
  const { t } = usePrefs();
  const query = useClientPortal();
  const [show, setShow] = useUrlFilter('show', ['all'] as const);
  if (!query.data) return <PortalPending query={query} />;
  const { projects, today } = query.data;
  const { soon } = upcomingMilestones(projects, today);
  const all = projects.flatMap((p) => p.milestones.map((m) => ({ p, m }))).sort((a, b) => a.m.dueDate.localeCompare(b.m.dueDate));
  const chips = [
    { key: '' as const, label: t('Next {n} days', { n: UPCOMING_DAYS }), n: soon.length },
    { key: 'all' as const, label: t('All milestones'), n: all.length },
  ];
  return (
    <MilestoneList
      title="Milestones"
      note={t('Across all your projects.')}
      empty={show ? 'No milestones have been shared yet' : 'No milestones are due soon'}
      filter={
        <div className="cx-filters" style={{ margin: '0 0 16px' }}>
          {chips.map((c) => (
            <button key={c.key} type="button" className="cx-chip" aria-pressed={show === c.key} onClick={() => setShow(c.key)}>{c.label} · {c.n}</button>
          ))}
        </div>
      }
      rows={(show ? all : soon).map(({ p, m }) => ({ id: m.id, name: m.name, dueDate: m.dueDate, state: m.state, project: p }))}
    />
  );
}

interface ApiRequirement {
  id: string;
  code: string;
  title: string;
  awaiting_your_answer: boolean;
  current: { published_at: string; published_by: string | null };
}

/** What the "Awaiting your input" card counts: requirements whose current version waits for the client. */
export function ClientAwaitingInputPage() {
  const { t, lang } = usePrefs();
  const portal = useClientPortal();
  const waiting = (portal.data?.projects ?? []).filter((p) => p.clientActions > 0);
  const lists = useQueries({
    queries: waiting.map((p) => ({
      queryKey: ['client', 'requirements', p.id],
      queryFn: () => api<{ items: ApiRequirement[] }>(`/client/projects/${p.id}/requirements`),
    })),
  });
  if (!portal.data) return <PortalPending query={portal} />;
  if (lists.some((l) => l.isError)) return <ErrorCard onRetry={() => lists.forEach((l) => l.isError && void l.refetch())} />;
  if (lists.some((l) => !l.data)) return <LoadingCard />;

  const rows = waiting.flatMap((p, i) => lists[i].data!.items.filter((r) => r.awaiting_your_answer).map((r) => ({ p, r })));
  return (
    <CountedList
      back={paths.clientHome}
      title="Awaiting your input"
      note={rows.length ? t('Your Project Manager is waiting for your answer on these.') : undefined}
      count={rows.length}
      empty="No input needed from you"
      columns={['Requirement', 'Project', 'Sent by', 'Published']}
      rows={rows.map(({ p, r }) => ({
        key: r.id,
        cells: [
          <span className="ph-name">{r.code} · {r.title}</span>,
          <Link to={paths.clientProject(p.id)}>{p.name}</Link>,
          r.current.published_by ?? '–',
          paddedDate(lang, r.current.published_at.slice(0, 10)),
        ],
      }))}
    />
  );
}
