import { useState } from 'react';
import { useAuth } from '@/features/auth/AuthContext';
import { ApiError } from '@/shared/api/client';
import { useToast } from '@/shared/ui/Toast';
import { HEALTH_LABEL } from './labels';
import { downloadReportPdf, downloadSharedReportPdf, useClientReport, useClientSharedReport, useClientSharedReports, type SharedReportDetail } from './reportsApi';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { paths } from '@/app/routes';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { usePortalPaths } from './portalPaths';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { longDate, paddedDate, pct } from './format';
import { Icon } from './icons';
import { useProjectContext } from './ClientProjectLayout';
import { EmptyCard } from './ui';
import { ReportSections, WrittenSections } from '@/features/reports/ReportSections';
import { KIND_LABEL as REPORT_LABEL, ReportDialog, ReportPreview, periodText } from '@/features/reports/ProjectReportsPages';
import { useReportOptions, useStaffReports, type ReportKind } from '@/features/reports/reportsStaffApi';
import './clientScreens.css';

const backIcon = (
  <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
    <path d="M10.5 6H1.5M5 2.5L1.5 6 5 9.5" stroke="#124F94" strokeWidth="1.4" />
  </svg>
);

/** One line of the report library: a report the client made, or one the project team shared with them. */
interface LibraryRow {
  id: string;
  title: string;
  kind: ReportKind;
  period: string;
  by: string;
  created: string | null;
  draft: boolean;
  to: string;
}

/** Reports tab: the client's own reports with the ones the team shared, then the published status reports. */
export function ClientReportsPage() {
  const pp = usePortalPaths();
  const toast = useToast();
  const navigate = useNavigate();
  const isClient = useAuth().user?.role === 'client';
  const { project } = useProjectContext();
  const { t, lang } = usePrefs();
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState<'all' | 'draft' | 'shared'>('all');
  const [generating, setGenerating] = useState(false);
  const own = useStaffReports(project.id, 'client', isClient);
  const sharedList = useClientSharedReports(project.id);

  if ((isClient && own.isError) || sharedList.isError) return <ErrorState title="We couldn’t load the reports" onRetry={() => { void own.refetch(); void sharedList.refetch(); }} />;
  if ((isClient && !own.data) || !sharedList.data) return <LoadingState title="Loading reports" />;

  const rows: LibraryRow[] = [
    ...(own.data?.items ?? []).map((r) => ({
      id: r.id, title: r.title, kind: r.kind, period: periodText(r, t('Overall')), by: r.prepared_by.name,
      created: r.created_at, draft: r.shared_with.length === 0, to: paths.clientOwnReport(project.id, r.id),
    })),
    ...sharedList.data.items.filter((r) => !(own.data?.items ?? []).some((mine) => mine.id === r.id)).map((r) => ({
      id: r.id, title: r.title, kind: r.kind, period: periodText(r, t('Overall')), by: r.prepared_by,
      created: r.shared_at, draft: false, to: pp.report(project.id, r.id),
    })),
  ].sort((a, b) => (b.created ?? '').localeCompare(a.created ?? ''));
  const q = search.trim().toLowerCase();
  const shown = rows.filter((r) => (filter === 'all' || r.draft === (filter === 'draft')) && (!q || `${r.title} ${t(REPORT_LABEL[r.kind])}`.toLowerCase().includes(q)));
  const published = project.reports.filter((r) => !q || r.title.toLowerCase().includes(q));
  const drafts = rows.filter((r) => r.draft).length;
  const tabs = [['all', 'All reports', rows.length], ['draft', 'Drafts', drafts], ['shared', 'Shared', rows.length - drafts]] as const;

  return (
    <>
      <section className="rep" aria-label={t('Reports')} style={{ marginTop: 20 }}>
        <div className="rep-head">
          <div>
            <h2>{t('Reports')}</h2>
            <p>{t('Create, review and share project updates in one place.')}</p>
          </div>
          {isClient && <button type="button" className="btn" onClick={() => setGenerating(true)}>+ {t('Generate report')}</button>}
        </div>

        <div className="req-filters rep-filters" role="tablist" aria-label={t('Filter reports')}>
          {tabs.map(([f, label, n]) => (
            <button key={f} type="button" role="tab" aria-selected={filter === f} className={filter === f ? 'req-on' : undefined} onClick={() => setFilter(f)}>
              {t(label)} <span>{n}</span>
            </button>
          ))}
          <input className="input rep-search" type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t('Search reports…')} aria-label={t('Search reports')} />
        </div>

        {shown.length === 0 ? (
          <EmptyState
            title={rows.length === 0 ? 'No reports yet' : 'No reports match'}
            text={rows.length === 0 ? 'Generate a report and send it to your project team.' : 'Try another filter or search.'}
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
                    <div className="rep-sub">{t(REPORT_LABEL[r.kind])} · {t('Created by {name}', { name: r.by })}</div>
                  </div>
                </div>
                <span>{r.period}</span>
                <span>{r.created ? paddedDate(lang, r.created.slice(0, 10)) : '–'}</span>
                <span><span className={r.draft ? 'rep-draft' : 'rep-draft rep-shared'}><i />{t(r.draft ? 'Draft' : 'Shared')}</span></span>
                <Link className="rep-open" to={r.to}>{t('Open report')} →</Link>
              </div>
            ))}
            <div className="rep-libf">
              <span>{t(shown.length === 1 ? '1 report' : '{n} reports', { n: shown.length })}</span>
              <span>{t('Only you see a draft until you send it.')}</span>
            </div>
          </div>
        )}
        {generating && <ReportDialog projectId={project.id} projectName={project.name} side="client" onClose={() => setGenerating(false)} onCreated={(r) => navigate(paths.clientOwnReport(project.id, r.id))} />}
      </section>

      {!!project.reports.length && (
        <section className="cx-card cx-lib" aria-label={t('Published status reports')} style={{ marginTop: 32 }}>
          <div className="cx-lhd"><b>{t('Published status reports')}</b><span>{project.name}</span></div>
          <div className="cx-cols">
            <span>{t('Report')}</span>
            <span>{t('Report date')}</span>
            <span>{t('Published')}</span>
            <span>{t('Status')}</span>
            <span />
          </div>
          {published.map((r) => (
            <div className="cx-rr" key={r.id}>
              <div className="cx-nm2">
                <span className="cx-ib"><Icon name="file" className="cx-ico cx-18" /></span>
                <div>
                  <div className="cx-t"><Link to={pp.report(project.id, r.id)}>{r.title}</Link></div>
                  <div className="cx-s">{project.publishedBy ? t('Project status · Shared by {name}', { name: project.publishedBy.name }) : t('Project status')}</div>
                </div>
              </div>
              <div className="cx-d">{paddedDate(lang, r.reportDate)}</div>
              <div className="cx-d">{paddedDate(lang, r.publishedAt.slice(0, 10))}</div>
              <div><span className="cx-st"><i />{t('Published')}</span></div>
              <button type="button" className="cx-btn cx-dl" onClick={() => { if (!isClient) return window.print(); void downloadReportPdf(project.id, r.id, r.reportDate).catch(() => toast.error(t('The report could not be downloaded.'))); }}>
                <Icon name="download" className="cx-ico cx-14" /> {t('Download')}
              </button>
            </div>
          ))}
          <div className="cx-cnt">{t(published.length === 1 ? '1 report' : '{n} reports', { n: published.length })}</div>
        </section>
      )}
    </>
  );
}

/** A report the client made: preview, download, send, edit and delete. */
export function ClientOwnReportPage() {
  const { project } = useProjectContext();
  const options = useReportOptions(project.id, true).data;
  const unavailable = options ? (['project_manager', 'account_manager', 'manager'] as const).filter((a) => !options.recipients.includes(a)) : [];
  return (
    <div style={{ marginTop: 20 }}>
      <ReportPreview projectId={project.id} projectName={project.name} side="client" backTo={paths.clientReports(project.id)} unavailable={[...unavailable]} />
    </div>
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
          <button type="button" className="cx-btn cx-dl" onClick={() => downloadSharedReportPdf(projectId, report.id, report.title, !isClient).catch(() => toast.error(t('The report could not be downloaded.')))}>
            <Icon name="download" className="cx-ico cx-14" /> {t('Download')}
          </button>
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
        <div className="cp-note">{t('Shared with your client organisation. Internal comments and working drafts are excluded.')}</div>
      </div>
    </div>
  );
}
