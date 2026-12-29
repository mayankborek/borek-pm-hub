import { useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useProjectContext } from '@/features/client/ClientProjectLayout';
import { paddedDate } from '@/features/client/format';
import { useClientSharedReports } from '@/features/client/reportsApi';
import { Icon } from '@/features/client/icons';
import { ListPager, usePaged } from '@/features/admin/AdminUi';
import { ErrorState, LoadingState } from '@/shared/ui/States';

const KIND_LABEL = {
  tasks: 'Task report',
  milestones: 'Milestone report',
  change_requests: 'Change request report',
  project_status: 'Project status report',
  other: 'Custom report',
  steering: 'Steering summary',
  ai: 'AI report',
} as const;

interface Row {
  id: string;
  title: string;
  kind: string;
  by: string;
  period: string;
  shared: string | null;
}

/** Reports tab: every report shared with the Account Manager, newest first, in the shared list card. */
export function AmReportsPage() {
  const { project } = useProjectContext();
  const { t, lang } = usePrefs();
  const [q, setQ] = useState('');
  const shared = useClientSharedReports(project.id);

  const rows: Row[] = [
    ...project.reports.map((r) => ({
      id: r.id,
      title: r.title,
      kind: t('Project status report'),
      by: project.publishedBy?.name ?? '',
      period: paddedDate(lang, r.reportDate),
      shared: r.publishedAt.slice(0, 10),
    })),
    ...(shared.data?.items ?? []).map((r) => ({
      id: r.id,
      title: r.title,
      kind: t(KIND_LABEL[r.kind]),
      by: r.prepared_by,
      period: r.period_start && r.period_end ? `${paddedDate(lang, r.period_start)} – ${paddedDate(lang, r.period_end)}` : t('Overall'),
      shared: r.shared_at?.slice(0, 10) ?? null,
    })),
  ].sort((a, b) => (b.shared ?? '').localeCompare(a.shared ?? ''));
  const needle = q.trim().toLowerCase();
  const shown = rows.filter((r) => !needle || `${r.title} ${r.kind}`.toLowerCase().includes(needle));

  const paged = usePaged(shown);
  if (shared.isError) return <ErrorState title="We couldn’t load the reports" onRetry={() => void shared.refetch()} />;
  if (!shared.data) return <LoadingState title="Loading reports" />;

  return (
    <section className="pm-list" aria-labelledby="am-reports-title">
      <div className="pm-tab-head"><h2 id="am-reports-title">{t('Reports')}</h2></div>
      <div className="workdesk-list">
        {rows.length > 0 && (
          <div className="workdesk-controls">
            <label className="workdesk-search">
              <Icon name="search" />
              <input type="search" value={q} onChange={(e) => { setQ(e.target.value); paged.setPage(1); }} placeholder={t('Search reports…')} aria-label={t('Search reports')} />
            </label>
          </div>
        )}
        {shown.length === 0 ? (
          <div className="workdesk-empty">
            <h3>{t(rows.length === 0 ? 'No reports yet' : 'No reports match')}</h3>
            {rows.length === 0 ? <p>{t('Reports shared with you appear here.')}</p> : <button type="button" onClick={() => setQ('')}>{t('Clear search')}</button>}
          </div>
        ) : (
          <div className="pm-list-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">{t('Report')}</th>
                  <th scope="col">{t('Reporting period')}</th>
                  <th scope="col">{t('Shared on')}</th>
                  <td />
                </tr>
              </thead>
              <tbody>
                {paged.shown.map((r) => (
                  <tr key={r.id}>
                    <th scope="row">
                      <Link to={paths.amReport(project.id, r.id)}>{r.title}</Link>
                      <small>{r.kind}{r.by ? ` · ${t('Created by {name}', { name: r.by })}` : ''}</small>
                    </th>
                    <td>{r.period}</td>
                    <td>{r.shared ? paddedDate(lang, r.shared) : '–'}</td>
                    <td className="go"><Icon name="arrow" /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <ListPager paged={paged} label="Showing {from}–{to} of {total} reports" />
      </div>
    </section>
  );
}
