import { useState } from 'react';
import { useAuth } from '@/features/auth/AuthContext';
import { ApiError } from '@/shared/api/client';
import { useToast } from '@/shared/ui/Toast';
import { HEALTH_LABEL } from './labels';
import { downloadReportPdf, downloadSharedReportPdf, useClientReport, useClientSharedReport, useClientSharedReports, type SharedReportDetail } from './reportsApi';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { ListPager, usePaged } from '@/features/admin/AdminUi';
import { usePortalPaths } from './portalPaths';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { longDate, paddedDate, pct } from './format';
import { Icon } from './icons';
import { useProjectContext } from './ClientProjectLayout';
import { EmptyCard } from './ui';
import { BorekPages } from '@/features/reports/BorekPages';
import { ReportSections, WrittenSections } from '@/features/reports/ReportSections';
import { KIND_LABEL as REPORT_LABEL, ReportDialog, ReportPreview, periodText } from '@/features/reports/ProjectReportsPages';
import { useReportOptions, useStaffReports } from '@/features/reports/reportsStaffApi';
import '@/features/dashboard/pmList.css';
import './clientScreens.css';

const backIcon = (
  <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
    <path d="M10.5 6H1.5M5 2.5L1.5 6 5 9.5" stroke="#124F94" strokeWidth="1.4" />
  </svg>
);

/** One line of the list: a report the client made, one the project team shared, or a published status report. */
interface ReportRow {
  id: string;
  title: string;
  type: string;
  period: string;
  by: string;
  on: string;
  draft: boolean;
  to: string;
}

/** Reports tab: the client's own reports, the ones the team shared and the published status reports in one list, newest first. */
export function ClientReportsPage() {
  const navigate = useNavigate();
  const { project } = useProjectContext();
  const { t, lang } = usePrefs();
  const [q, setQ] = useState('');
  const [state, setState] = useState<'' | 'draft' | 'shared'>('');
  const [generating, setGenerating] = useState(false);
  const own = useStaffReports(project.id, 'client', true);
  const shared = useClientSharedReports(project.id);

  const mine = own.data?.items ?? [];
  const rows: ReportRow[] = [
    ...mine.map((r) => ({
      id: r.id, title: r.title, type: REPORT_LABEL[r.kind], period: periodText(r, t('Overall')), by: r.prepared_by.name,
      on: r.created_at, draft: r.shared_with.length === 0, to: paths.clientOwnReport(project.id, r.id),
    })),
    ...(shared.data?.items ?? []).filter((r) => !mine.some((m) => m.id === r.id)).map((r) => ({
      id: r.id, title: r.title, type: REPORT_LABEL[r.kind], period: periodText(r, t('Overall')), by: r.prepared_by,
      on: r.shared_at ?? '', draft: false, to: paths.clientReport(project.id, r.id),
    })),
    ...project.reports.map((r) => ({
      id: r.id, title: r.title, type: 'Project status report', period: paddedDate(lang, r.reportDate), by: project.publishedBy?.name ?? '',
      on: r.publishedAt, draft: false, to: paths.clientReport(project.id, r.id),
    })),
  ].sort((x, y) => y.on.localeCompare(x.on));
  const needle = q.trim().toLowerCase();
  const shown = rows.filter((r) => (!state || r.draft === (state === 'draft')) && (!needle || `${r.title} ${t(r.type)}`.toLowerCase().includes(needle)));
  const paged = usePaged(shown);
  const { setPage } = paged;

  if (own.isError || shared.isError) return <ErrorState title="We couldn’t load the reports" onRetry={() => { void own.refetch(); void shared.refetch(); }} />;
  if (!own.data || !shared.data) return <LoadingState title="Loading reports" />;
  const drafts = rows.filter((r) => r.draft).length;

  return (
    <>
      <section className="pm-desk pm-list am-desk am-table" aria-labelledby="client-reports-title">
        <div className="pm-tab-head">
          <h2 id="client-reports-title">{t('Reports')}</h2>
          <button type="button" className="btn primary" onClick={() => setGenerating(true)}>{t('Generate report')}</button>
        </div>
        <div className="workdesk-list">
          {rows.length > 0 && (
            <div className="workdesk-controls">
              <div className="pm-list-tools">
                <label className="workdesk-search">
                  <Icon name="search" />
                  <input type="search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder={t('Search reports')} aria-label={t('Search reports')} />
                </label>
                <select value={state} aria-label={t('Filter reports')} onChange={(e) => { setState(e.target.value as typeof state); setPage(1); }}>
                  <option value="">{t('All reports')} ({rows.length})</option>
                  <option value="draft">{t('Drafts')} ({drafts})</option>
                  <option value="shared">{t('Shared')} ({rows.length - drafts})</option>
                </select>
              </div>
            </div>
          )}
          {shown.length === 0 ? (
            <div className="workdesk-empty">
              <h3>{t(rows.length ? 'No reports match' : 'No reports yet')}</h3>
              {rows.length > 0 && <button type="button" onClick={() => { setQ(''); setState(''); }}>{t('Clear filters')}</button>}
            </div>
          ) : (
            <div className="pm-list-scroll">
              <table>
                <thead>
                  <tr>
                    <th scope="col">{t('Report')}</th>
                    <th scope="col">{t('Reporting period')}</th>
                    <th scope="col">{t('Status')}</th>
                    <th scope="col">{t('Date')}</th>
                    <td />
                  </tr>
                </thead>
                <tbody>
                  {paged.shown.map((r) => (
                    <tr key={r.id}>
                      <th scope="row">
                        <Link to={r.to}>{r.title}</Link>
                        <small>{t(r.type)}{r.by && ` · ${t('Created by {name}', { name: r.by })}`}</small>
                      </th>
                      <td>{r.period}</td>
                      <td><span className={`workdesk-status${r.draft ? '' : ' is-done'}`}><i aria-hidden="true" />{t(r.draft ? 'Draft' : 'Shared')}</span></td>
                      <td>{r.on ? paddedDate(lang, r.on.slice(0, 10)) : '–'}</td>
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
      {/* Outside the list: its button styles would reach into the popup. */}
      <div className="rep">{generating && <ReportDialog projectId={project.id} projectName={project.name} side="client" onClose={() => setGenerating(false)} onCreated={(r) => navigate(paths.clientOwnReport(project.id, r.id))} />}</div>
    </>
  );
}

/** A report the client made: preview, download, send, edit and delete. */
export function ClientOwnReportPage() {
  const { project } = useProjectContext();
  const options = useReportOptions(project.id, true).data;
  const unavailable = options ? (['project_manager', 'account_manager', 'manager'] as const).filter((a) => !options.recipients.includes(a)) : [];
  return (
    <ReportPreview projectId={project.id} projectName={project.name} side="client" backTo={paths.clientReports(project.id)} unavailable={[...unavailable]} />
  );
}

const periodLabel = (lang: Parameters<typeof longDate>[0], r: { period_start: string | null; period_end: string | null }, overall: string) =>
  r.period_start && r.period_end ? `${longDate(lang, r.period_start)} – ${longDate(lang, r.period_end)}` : overall;

/** A generated report the project team shared with the client: the same key figures, facts and tables as the PDF. */
function SharedReportView({ projectId, report }: { projectId: string; report: SharedReportDetail }) {
  const pp = usePortalPaths();
  const { t, lang } = usePrefs();
  const toast = useToast();
  const isClient = useAuth().user?.role === 'client';
  const c = report.content;
  if (!isClient) {
    // Account Managers and Managers read what the project team made: the same A4 page as its PDF.
    return (
      <div className="rep" style={{ marginTop: 20 }}>
        <Link className="rep-back" to={pp.reports(projectId)}>← {t('All reports')}</Link>
        <div className="rep-head">
          <h2>{t('Report preview')}</h2>
          <button type="button" className="btn" onClick={() => downloadSharedReportPdf(projectId, report.id, report.title, true).catch(() => toast.error(t('The report could not be downloaded.')))}>{t('Save as PDF')}</button>
        </div>
        <BorekPages projectId={projectId} reportId={report.id} version={report.version ?? 1} />
      </div>
    );
  }
  return (
    <div className="cp-rd">
      <Link className="cp-back" to={pp.reports(projectId)}>
        {backIcon}
        {t('Back')}
      </Link>
      <h2>{report.title}</h2>
      <div className="cp-card">
        <div className="cp-val" style={{ marginTop: 0, fontSize: 'var(--fs-12)' }}>{t('Prepared by {name}', { name: report.prepared_by })}</div>
        <div className="cp-lbl">{t('Reporting period')}</div>
        <div className="cp-val" style={{ marginTop: 12 }}>{periodLabel(lang, report, t('Overall'))}</div>
        {report.shared_at && (
          <>
            <div className="cp-lbl">{t('Shared on')}</div>
            <div className="cp-val" style={{ marginTop: 12 }}>{longDate(lang, report.shared_at.slice(0, 10))}</div>
          </>
        )}
        {c.facts.map((f) => (
          <div key={f.key}>
            <div className="cp-lbl">{t(f.label)}</div>
            <div className="cp-val" style={{ marginTop: 12 }}>{f.value}</div>
          </div>
        ))}
        {c.kpis.map((k) => (
          <div key={k.key}>
            <div className="cp-lbl">{t(k.label)}</div>
            <div className="cp-big">{k.value}</div>
          </div>
        ))}
        {c.distribution.some((d) => d.count > 0) && (
          <div>
            <div className="cp-lbl">{t('By status')}</div>
            <div className="cp-val" style={{ marginTop: 12 }}>{c.distribution.filter((d) => d.count > 0).map((d) => `${t(d.label)} ${d.count}`).join(' · ')}</div>
          </div>
        )}
        {report.summary && (
          <div>
            <div className="cp-lbl">{t('Summary')}</div>
            <div className="cp-val" style={{ marginTop: 12, whiteSpace: 'pre-line' }}>{report.summary}</div>
          </div>
        )}
        <ReportSections sections={c.sections ?? []} />
        <WrittenSections sections={c.written ?? []} />
        {c.tables.map((tb) => (
          <div key={tb.key} style={{ overflowX: 'auto' }}>
            <div className="cp-lbl">{t(tb.heading)}</div>
            <table style={{ width: '100%', marginTop: 12, fontSize: 'var(--fs-12)', textAlign: 'left' }}>
              <thead><tr>{tb.columns.map((col) => <th key={col}>{t(col)}</th>)}</tr></thead>
              <tbody>
                {tb.rows.map((row, i) => <tr key={i}>{row.map((cell, j) => <td key={j}>{/^\d{4}-\d{2}-\d{2}$/.test(cell) ? paddedDate(lang, cell) : cell}</td>)}</tr>)}
              </tbody>
            </table>
          </div>
        ))}
        <div style={{ marginTop: 16 }}>
          <button type="button" className="btn primary" onClick={() => downloadSharedReportPdf(projectId, report.id, report.title).catch(() => toast.error(t('The report could not be downloaded.')))}>{t('Download')}</button>
        </div>
        {!report.from_client && <div className="cp-note">{t('Shared with your client organisation. Internal comments and working drafts are excluded.')}</div>}
      </div>
    </div>
  );
}

/** One report. `backTo` replaces the project's Reports tab as the way back. */
export function ClientReportPage({ backTo }: { backTo?: string }) {
  const pp = usePortalPaths();
  const { reportId } = useParams();
  const { project } = useProjectContext();
  const { t, lang } = usePrefs();
  const toast = useToast();
  const isClient = useAuth().user?.role === 'client';
  const report = project.reports.find((r) => r.id === reportId);
  const detail = useClientReport(project.id, report?.id).data;
  const by = detail?.published_by ?? project.publishedBy;
  const shared = useClientSharedReport(project.id, report ? undefined : reportId);

  if (!report && shared.data) return <SharedReportView projectId={project.id} report={shared.data} />;
  if (!report && shared.isPending && shared.fetchStatus === 'fetching') return <p className="cp-empty" role="status">{t('Loading…')}</p>;
  if (!report) {
    // Stop loading on any failure: 403 reads as Access denied, 404 (and an unusable id) as Not found, anything else as a failed load. No retry loop.
    const status = shared.error instanceof ApiError ? shared.error.status : 0;
    const back = <Link to={backTo ?? pp.reports(project.id)}>{t('Back to reports')}</Link>;
    if (status === 403) return <EmptyCard title="Access denied" text="You do not have access to this report." action={back} />;
    if (status === 0 && shared.isError) return <EmptyCard title="Could not load this report" text="The report could not be loaded. Please try again later." action={back} />;
    return <EmptyCard title="Report not found" text="This report does not exist or has not been shared with you." action={back} />;
  }

  return (
    <div className="cp-rd">
      <Link className="cp-back" to={backTo ?? pp.reports(project.id)}>
        {backIcon}
        {t('Back')}
      </Link>
      <h2>{report.title}</h2>
      <div className="cp-card">
        {by && (
          <div className="cp-val" style={{ marginTop: 0, fontSize: 'var(--fs-12)' }}>
            {t('Published by {name} · {role}', { name: by.name, role: t(by.role) })}
          </div>
        )}
        <div className="cp-lbl">{t('Report date')}</div>
        <div className="cp-val" style={{ marginTop: 12 }}>{longDate(lang, report.reportDate)}</div>
        <div className="cp-lbl">{t('Published on')}</div>
        <div className="cp-val" style={{ marginTop: 12 }}>{longDate(lang, report.publishedAt.slice(0, 10))}</div>
        <div className="cp-lbl">{t('Project status')}</div>
        <div className="cp-val" style={{ marginTop: 12 }}>{t(HEALTH_LABEL[report.health])}</div>
        <div className="cp-lbl">{t('Published progress')}</div>
        <div className="cp-big">{pct(report.progress)}</div>
        <div className="cp-lbl" style={{ marginTop: 14 }}>{t('Delivery summary')}</div>
        <div className="cp-val" style={{ marginTop: 12 }}>{report.summary}</div>
        {([['Achievements', detail?.achievements], ['Next steps', detail?.next_steps], ['Risks', detail?.risks]] as const).map(
          ([label, text]) =>
            text && (
              <div key={label}>
                <div className="cp-lbl">{t(label)}</div>
                <div className="cp-val" style={{ marginTop: 12, whiteSpace: 'pre-line' }}>{text}</div>
              </div>
            ),
        )}
        {isClient && (
          <div style={{ marginTop: 16 }}>
            <button type="button" className="btn primary" onClick={() => downloadReportPdf(project.id, report.id, report.reportDate).catch(() => toast.error(t('The report could not be downloaded.')))}>{t('Download')}</button>
          </div>
        )}
        <div className="cp-note">{t('Shared with your client organisation. Internal comments and working drafts are excluded.')}</div>
      </div>
    </div>
  );
}
