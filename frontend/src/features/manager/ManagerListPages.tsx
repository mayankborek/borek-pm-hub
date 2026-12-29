import { paths } from '@/app/routes';
import { HealthChip } from '@/features/accountManager/AmProjectParts';
import { sharedReports, UPCOMING_DAYS, useClientPortal } from '@/features/client/clientPortalApi';
import { longDate } from '@/features/client/format';
import { HEALTH_LABEL, MILESTONE_BADGE } from '@/features/client/labels';
import { PortalPending } from '@/features/client/ui';
import { MILESTONE_CHIP, PortfolioList } from '@/features/dashboard/PortfolioList';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useManagerDashboard } from './managerDashboardApi';

/** The lists behind two number cards of the Manager's overview. Each uses the data its card counts. */

/** Open milestones due in the next days, soonest first. */
export function ManagerUpcomingMilestonesPage() {
  const { t, lang } = usePrefs();
  const query = useManagerDashboard();
  if (!query.data) return <PortalPending query={query} />;
  const { today, upcoming_milestones: milestones } = query.data;
  const daysLeft = (due: string) => Math.round((Date.parse(due) - Date.parse(today)) / 86_400_000);
  return (
    <PortfolioList
      projectPath={paths.managerProject}
      title="Upcoming milestones"
      note={t('Next {n} days', { n: UPCOMING_DAYS })}
      search="Search milestones"
      columns={['Milestone', 'Status', 'Due date', 'Days left']}
      empty="No milestones are due soon"
      noMatch="No milestones match"
      footer="Showing {from}–{to} of {total} milestones"
      rows={milestones.map((m) => {
        const { label } = MILESTONE_BADGE[m.state];
        const days = daysLeft(m.due_date);
        return {
          id: m.id,
          to: paths.managerMilestones(m.project.id),
          name: m.name,
          project: m.project,
          status: m.state,
          statusLabel: label,
          cells: [
            <span className={`workdesk-status${MILESTONE_CHIP[m.state] ?? ''}`}><i aria-hidden="true" />{t(label)}</span>,
            longDate(lang, m.due_date),
            days === 0 ? t('Due today') : days,
          ],
        };
      })}
    />
  );
}

/** Every published status report, newest first. */
export function ManagerSharedReportsPage() {
  const { lang } = usePrefs();
  const query = useClientPortal();
  if (!query.data) return <PortalPending query={query} />;
  return (
    <PortfolioList
      projectPath={paths.managerProject}
      title="Shared reports"
      search="Search reports…"
      columns={['Report', 'Project status', 'Progress', 'Published']}
      empty="No reports have been shared yet"
      noMatch="No reports match"
      footer="Showing {from}–{to} of {total} reports"
      rows={sharedReports(query.data.projects).map(({ p, r }) => ({
        id: r.id,
        // The Reports tab holds the generated reports; published status reports have their own address.
        to: paths.managerStatusReport(p.id, r.id),
        name: r.title,
        project: p,
        status: r.health,
        statusLabel: HEALTH_LABEL[r.health],
        cells: [<HealthChip health={r.health} />, r.progress === null ? '—' : `${r.progress}%`, longDate(lang, r.publishedAt.slice(0, 10))],
      }))}
    />
  );
}
