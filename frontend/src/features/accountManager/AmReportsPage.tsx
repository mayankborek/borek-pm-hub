import { useState } from 'react';
import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useProjectContext } from '@/features/client/ClientProjectLayout';
import { paddedDate } from '@/features/client/format';
import { useClientSharedReports } from '@/features/client/reportsApi';
import { EmptyState } from '@/shared/ui/States';
import '@/features/projects/projects.css';
import '@/features/reports/reports.css';

const KIND_LABEL = {
  tasks: 'Task report',
  milestones: 'Milestone report',
  change_requests: 'Change request report',
  project_status: 'Project status report',
  other: 'Custom report',
} as const;

interface Row {
  id: string;
  title: string;
  kind: string;
  by: string;
  period: string;
  created: string | null;
}

/** Reports tab, laid out like the PM Reports library: every report shared with the Account Manager, newest first. */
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
      created: r.publishedAt.slice(0, 10),
    })),
    ...(shared.data?.items ?? []).map((r) => ({
      id: r.id,
      title: r.title,
      kind: t(KIND_LABEL[r.kind]),
      by: r.prepared_by,
      period: r.period_start && r.period_end ? `${paddedDate(lang, r.period_start)} – ${paddedDate(lang, r.period_end)}` : t('Overall'),
      created: r.shared_at?.slice(0, 10) ?? null,
    })),
  ].sort((a, b) => (b.created ?? '').localeCompare(a.created ?? ''));
  const needle = q.trim().toLowerCase();
  const shown = rows.filter((r) => !needle || `${r.title} ${r.kind}`.toLowerCase().includes(needle));

  return (
    <section className="rep" aria-label={t('Reports')} style={{ marginTop: 20 }}>
      <div className="rep-head">
        <div>
          <h2>{t('Reports')}</h2>
          <p>{t('Create, review and share project updates in one place.')}</p>
        </div>
      </div>

      <div className="req-filters rep-filters" role="tablist" aria-label={t('Filter reports')}>
        <button type="button" role="tab" aria-selected className="req-on">{t('All reports')} <span>{rows.length}</span></button>
        <input className="input rep-search" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('Search reports…')} aria-label={t('Search reports')} />
      </div>

      {shown.length === 0 ? (
        <EmptyState
          title={rows.length === 0 ? 'No reports yet' : 'No reports match'}
          text={rows.length === 0 ? 'Reports shared with you appear here.' : 'Try another filter or search.'}
        />
      ) : (
        <div className="rep-lib">
          <div className="rep-libh"><b>{t('Report library')}</b><span>{project.name}</span></div>
          <div className="rep-cols"><span>{t('Report')}</span><span>{t('Reporting period')}</span><span>{t('Created')}</span><span>{t('Status')}</span><span /></div>
          {shown.map((r) => (
            <div className="rep-row" key={r.id}>
              <div className="rep-name">
                <span className="rep-ico" aria-hidden="true">▤</span>
                <div>
                  <div className="rep-ttl">{r.title}</div>
                  <div className="rep-sub">{r.kind}{r.by ? ` · ${t('Created by {name}', { name: r.by })}` : ''}</div>
                </div>
              </div>
              <span>{r.period}</span>
              <span>{r.created ? paddedDate(lang, r.created) : '–'}</span>
              <span><span className="rep-draft rep-shared"><i />{t('Shared')}</span></span>
              <Link className="rep-open" to={paths.amReport(project.id, r.id)}>{t('Open report')} →</Link>
            </div>
          ))}
          <div className="rep-libf">
            <span>{t(shown.length === 1 ? '1 report' : '{n} reports', { n: shown.length })}</span>
          </div>
        </div>
      )}
    </section>
  );
}
