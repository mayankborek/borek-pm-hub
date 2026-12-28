import { Link, useLocation } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import './dashboardTabs.css';

interface TabSet {
  overview: string;
  projects: string;
  health: string;
  changeRequests: string;
  /** Lists opened from the Overview's number cards; they stay under the Overview tab. */
  lists: string[];
}

/** The four Dashboard pages per role. PMs reach them from the sidebar; the other roles also get tabs. */
export const PM_TABS: TabSet = {
  overview: paths.dashboard,
  projects: paths.projects,
  health: paths.portfolioHealth,
  changeRequests: paths.allChangeRequests,
  lists: [paths.blockedTasks, paths.overdueTasks],
};
export const AM_TABS: TabSet = {
  overview: paths.amHome,
  projects: paths.amProjects,
  health: paths.amPortfolioHealth,
  changeRequests: paths.amAllChangeRequests,
  lists: [paths.amBlockedTasks, paths.amOverdueTasks],
};
export const MANAGER_TABS: TabSet = {
  overview: paths.managerHome,
  projects: paths.managerProjects,
  health: paths.managerPortfolioHealth,
  changeRequests: paths.managerAllChangeRequests,
  lists: [paths.managerSharedReports, paths.managerUpcomingMilestones],
};

const trim = (pathname: string) => pathname.replace(/\/+$/, '');

/** True on the four tab pages and the lists behind the number cards; false inside a project, a request or a task. */
export function isDashboardPage(tabs: TabSet, pathname: string) {
  const at = trim(pathname);
  return [tabs.overview, tabs.projects, tabs.health, tabs.changeRequests, ...tabs.lists].includes(at);
}

/** Overview, Projects, All Projects Status and Change Requests, above each of the four pages. */
export function DashboardTabs({ tabs }: { tabs: TabSet }) {
  const { t } = usePrefs();
  const at = trim(useLocation().pathname);
  if (!isDashboardPage(tabs, at)) return null;
  const items: [string, string][] = [
    [tabs.overview, 'Overview'],
    [tabs.projects, 'Projects'],
    [tabs.health, 'All Projects Status'],
    [tabs.changeRequests, 'Change Requests'],
  ];
  const active = tabs.lists.includes(at) ? tabs.overview : at;
  return (
    <nav className="dash-tabs" aria-label={t('Dashboard')}>
      {items.map(([to, label]) => (
        <Link key={to} to={to} className={to === active ? 'on' : undefined} aria-current={to === at ? 'page' : undefined}>
          {t(label)}
        </Link>
      ))}
    </nav>
  );
}
