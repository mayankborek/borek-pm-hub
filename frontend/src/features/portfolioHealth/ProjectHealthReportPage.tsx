import { useState, type ReactNode } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api, ApiError, applyAuth, describeApiError, retryUnlessClientError } from '@/shared/api/client';
import { env } from '@/shared/config/env';
import { paths } from '@/app/routes';
import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import './projectHealthReport.css';

/** Mirrors backend ProjectHealthReportOut (GET /projects/{id}/health-report). `sections` are the six cards exactly as the PDF draws them, so the screen and the PDF show the same facts, tables and colours. */
type Rag = 'green' | 'amber' | 'red';
interface SectionFact { label: string; value: string; colour: string | null }
interface Section {
  key: string;
  title: string;
  colour: string | null;
  status: string | null;
  facts: SectionFact[];
  table: { columns: string[]; rows: string[][] } | null;
  note: string | null;
}
interface Report {
  project_id: string;
  code: string;
  name: string;
  client_organisation: { id: string; name: string } | null;
  read_only: boolean;
  project_status: string;
  overall: { rag: Rag; reporting_date: string; reason: string };
  sections: Section[];
}


const useReport = (projectId: string) =>
  useQuery({ queryKey: ['projects', 'health-report', projectId], queryFn: () => api<Report>(`/projects/${projectId}/health-report`), enabled: !!projectId, retry: retryUnlessClientError });

/** The PDF is fetched as a blob (downloads need the auth header); it is built from the very same report. */
async function downloadReportPdf(projectId: string) {
  const headers = new Headers();
  applyAuth(headers);
  const res = await fetch(`${env.apiBaseUrl}/projects/${projectId}/health-report/pdf`, { headers });
  if (!res.ok) throw new ApiError(res.status, res.statusText, await res.json().catch(() => undefined));
  const name = /filename="?([^";]+)"?/.exec(res.headers.get('Content-Disposition') ?? '')?.[1] ?? 'project-health.pdf';
  const url = URL.createObjectURL(await res.blob());
  Object.assign(document.createElement('a'), { href: url, download: name }).click();
  URL.revokeObjectURL(url);
}

/** Where a key number leads, for the signed-in role. */
function useLinks(projectId: string) {
  const role = useAuth().user?.role;
  if (role === 'manager') return { project: paths.managerProject(projectId), requests: paths.managerAllChangeRequests, tasks: paths.managerBacklog(projectId), milestones: paths.managerProject(projectId) };
  if (role === 'account_manager') return { project: paths.amProject(projectId), requests: paths.amAllChangeRequests, tasks: paths.amProject(projectId), milestones: paths.amProject(projectId) };
  return { project: paths.project(projectId), requests: paths.projectChangeRequests(projectId), tasks: paths.projectList(projectId), milestones: paths.projectMilestones(projectId) };
}

/** Where a key number leads, by section and label. */
function targetOf(key: string, factLabel: string, links: ReturnType<typeof useLinks>): string | undefined {
  if (key === 'schedule' && factLabel !== 'Planned by today') return links.milestones;
  if (key === 'scope') return links.requests;
  if (key === 'delivery') return links.tasks;
  return undefined;
}

const SHORT = 18;

/** The one card every section uses: a title with its status, key numbers (each linking to its list), the section's table and, when there is nothing, "Nothing to report". */
function HealthCard({ section, to }: { section: Section; to: (label: string) => string | undefined }) {
  const { t } = usePrefs();
  const empty = section.facts.length === 0 && !section.table;
  const short = section.facts.filter((f) => f.value.length <= SHORT);
  const long = section.facts.filter((f) => f.value.length > SHORT);
  return (
    <section className="phr-card" aria-labelledby={`phr-${section.key}`} data-section={section.key}>
      <h3 id={`phr-${section.key}`}>
        {t(section.title)}
        {section.status && <span className={`phr-rag phr-${section.colour ?? 'neutral'}`}>{t(section.status)}</span>}
      </h3>
      {empty ? (
        <p className="phr-empty">{t('Nothing to report')}</p>
      ) : (
        <>
          {short.length > 0 && (
            <div className="phr-keys">
              {short.map((f) => (
                <Key key={f.label} value={t(f.value)} label={f.label} to={to(f.label)} tone={f.colour === 'red' ? 'bad' : undefined} />
              ))}
            </div>
          )}
          {long.length > 0 && (
            <dl className="phr-facts">
              {long.map((f) => (
                <div key={f.label}><dt>{t(f.label)}</dt><dd>{f.value}</dd></div>
              ))}
            </dl>
          )}
          {section.table && (
            <div className="phr-tablewrap">
              <table className="phr-table">
                <thead><tr>{section.table.columns.map((c) => <th key={c} scope="col">{t(c)}</th>)}</tr></thead>
                <tbody>
                  {section.table.rows.map((row, i) => (
                    <tr key={i}>{row.map((cell, j) => <td key={j}>{cell}</td>)}</tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {section.note && <p className="phr-more">{section.note}</p>}
        </>
      )}
    </section>
  );
}

function Key({ value, label: text, to, tone }: { value: ReactNode; label: string; to?: string; tone?: 'bad' }) {
  const { t } = usePrefs();
  const body = (
    <>
      <strong className={tone ? `phr-${tone}` : undefined}>{value}</strong>
      <span>{t(text)}</span>
    </>
  );
  return to ? <Link className="phr-key" to={to}>{body}</Link> : <div className="phr-key">{body}</div>;
}

/** Project Health of one project (CR 5): six fixed sections, always in this order, drawn from the same sections the PDF uses. */
export function ProjectHealthReportPage() {
  const { projectId = '' } = useParams();
  const { t } = usePrefs();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const report = useReport(projectId);
  const links = useLinks(projectId);
  const role = useAuth().user?.role;
  const backTo = role === 'manager' ? paths.managerPortfolioHealth : role === 'account_manager' ? paths.amPortfolioHealth : paths.portfolioHealth;

  if (report.isPending) return <LoadingState title="Loading project health" />;
  if (report.isError && report.error instanceof ApiError && [403, 404, 422].includes(report.error.status)) {
    const denied = report.error.status === 403;
    return (
      <EmptyState
        title={denied ? 'Access denied' : 'Project not found'}
        text={denied ? 'You do not have access to this project.' : 'This project does not exist or is no longer available.'}
        action={<Link className="btn secondary" to={backTo}>{t('Back to All Projects Status')}</Link>}
      />
    );
  }
  if (report.isError) return <ErrorState title="We couldn’t load the project health" text="Check your connection and try again." onRetry={() => void report.refetch()} />;
  const r = report.data;
  const exportPdf = () => {
    setBusy(true);
    downloadReportPdf(projectId)
      .catch((e) => toast.error(describeApiError(e, t('Could not export the report.'))))
      .finally(() => setBusy(false));
  };

  return (
    <div className="phr">
      <header className="phr-head">
        <div>
          <Link className="phr-back" to={paths.portfolioHealth}>← {t('All Projects Status')}</Link>
          <h2>{r.code} · {r.name}</h2>
          <p>{r.client_organisation?.name ?? t('Internal')}</p>
        </div>
        <button type="button" className="btn secondary" disabled={busy} onClick={exportPdf}>{t(busy ? 'Exporting…' : 'Export as PDF')}</button>
      </header>

      {r.read_only && (
        <p className="phr-readonly" role="note">
          {t('This project is archived or cancelled: you can read the report and export the PDF, nothing can be changed.')}
        </p>
      )}

      {r.sections.map((section) => (
        <HealthCard key={section.key} section={section} to={(label) => targetOf(section.key, label, links)} />
      ))}
    </div>
  );
}
