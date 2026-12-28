import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { parseApiError } from '@/features/projects/projectsApi';
import { ApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import { downloadPortfolioPdf, usePortfolioHealth, type HealthRow, type HealthSummary, type RoadmapType } from './portfolioHealthApi';
import { PortfolioRoadmap } from './PortfolioRoadmap';
import { localToday, mondayOf, weekOptions } from './weeks';
import { AttentionSection } from './AttentionSection';
import { BlockedTasksSection } from './BlockedTasksSection';
import { ClientTeamSection } from './ClientTeamSection';
import { HealthSection } from './HealthSection';
import './portfolioHealth.css';

type Filter = 'all' | 'needs_intervention' | 'needs_attention' | 'at_risk' | 'blocker' | 'no_developer' | 'stale';

/** The clickable counts. The numbers come from the server's summary, so they match the PDF; `external` = client tab only. */
const FILTERS: { key: Filter; label: string; warn: boolean; external?: boolean; count: (s: HealthSummary) => number }[] = [
  { key: 'all', label: 'All projects', warn: false, count: (s) => s.projects },
  { key: 'needs_intervention', label: 'Needs intervention', warn: true, count: (s) => s.by_health.needs_intervention },
  { key: 'needs_attention', label: 'Needs attention', warn: true, count: (s) => s.by_health.needs_attention },
  { key: 'at_risk', label: 'Client at risk', warn: true, external: true, count: (s) => s.client_at_risk },
  { key: 'blocker', label: 'Blockers', warn: true, count: (s) => s.blockers },
  { key: 'no_developer', label: 'No developer', warn: true, count: (s) => s.no_developer },
  { key: 'stale', label: 'Out of date', warn: true, count: (s) => s.stale_boards },
];

/** Same rules as the server's summary (app/portfolio_health/overview.py). */
const matches = (r: HealthRow, f: Filter) => {
  switch (f) {
    case 'all':
      return true;
    case 'needs_intervention':
    case 'needs_attention':
      return r.health.level === f;
    case 'at_risk':
      return r.project_type === 'external' && r.client.status === 'at_risk';
    case 'blocker':
      return r.team.blocker_status === 'blocker';
    case 'no_developer':
      return r.team.no_developer && r.status === 'active';
    case 'stale':
      return r.client.stale || r.team.stale;
  }
};

/**
 * All Projects Status, shared by the PM, Manager and Account Manager shells (each mounts it at its own URL). Everything comes from
 * one call, GET /portfolio-health (Manager: all projects, Account Manager: their clients', PM: the ones they lead): the verdict
 * per project, the status board parts and the counts. Only the lead PM edits (`can_edit` per row).
 */
export function PortfolioHealthPage() {
  const { user } = useAuth();
  const { t, lang } = usePrefs();
  const toast = useToast();
  const [type, setType] = useState<RoadmapType>('internal');
  const today = localToday();
  const [week, setWeek] = useState(mondayOf(today));
  const [filter, setFilter] = useState<Filter>('all');
  const [downloading, setDownloading] = useState(false);
  const health = usePortfolioHealth(type);
  // Milestone links from other screens arrive as ?project=<id>.
  const [params] = useSearchParams();

  if (!user) return null;
  if (health.isError && !health.data) {
    const denied = health.error instanceof ApiError && health.error.status === 403;
    return denied ? (
      <EmptyState title="No access" text="All Projects Status is for Managers, Account Managers and the PMs who lead projects." />
    ) : (
      <ErrorState title="We couldn’t load the projects" text={parseApiError(health.error).message} onRetry={() => void health.refetch()} />
    );
  }
  if (!health.data) return <LoadingState title="Loading project health" />;

  const { summary, projects } = health.data;
  const shown = projects.filter((r) => matches(r, filter));
  const filters = FILTERS.filter((f) => !f.external || type === 'external');

  const switchType = (next: RoadmapType) => {
    setType(next);
    setFilter('all');
  };
  const download = async () => {
    setDownloading(true);
    try {
      await downloadPortfolioPdf(type);
    } catch (err) {
      toast.error(parseApiError(err).message);
    } finally {
      setDownloading(false);
    }
  };

  return (
    <section className="ph">
      <h2 className="ph-sr">{t('All Projects Status')}</h2>

      <div className="ph-tabrow">
        <div className="ph-tabs" role="tablist" aria-label={t('Project type')}>
          {(['internal', 'external'] as const).map((k) => (
            <button key={k} type="button" role="tab" aria-selected={type === k} className={type === k ? 'on' : undefined} onClick={() => switchType(k)}>
              {t(k === 'internal' ? 'Internal Projects' : 'External Projects')}
            </button>
          ))}
        </div>
        <div className="ph-tools">
          <label className="ph-week">
            <span>{t('Roadmap week')}</span>
            <select className="input" value={week} onChange={(e) => setWeek(e.target.value)}>
              {weekOptions(today).map((m) => (
                <option key={m} value={m}>{t('Week of {date}', { date: weekLabel(m, lang) })}</option>
              ))}
            </select>
          </label>
          <button type="button" className="btn secondary ph-pdf" disabled={downloading || summary.projects === 0} onClick={() => void download()}>
            {t(downloading ? 'Preparing PDF…' : 'Download PDF')}
          </button>
        </div>
      </div>

      {health.isError && <p className="form-alert" role="alert">{t('Could not refresh. The figures below may be out of date.')}</p>}

      {summary.projects === 0 ? (
        <EmptyState
          title={type === 'internal' ? 'No internal projects' : 'No external projects'}
          text="Projects you lead (PM), your clients' projects (Account Manager) or all projects (Manager) appear here."
        />
      ) : (
        <>
          <Summary names={projects.map((p) => p.name)} summary={summary} today={health.data.today} lang={lang} />

          <div className="ph-kpis" role="group" aria-label={t('Filter projects')}>
            {filters.map((f) => {
              const n = f.count(summary);
              return (
                <button key={f.key} type="button" className={`ph-kpi${filter === f.key ? ' on' : ''}`} aria-pressed={filter === f.key} onClick={() => setFilter(f.key)}>
                  <strong className={f.warn && n > 0 ? 'ph-kpi-warn' : undefined}>{n}</strong>
                  <span>{t(f.label)}</span>
                </button>
              );
            })}
          </div>

          {/* Mayank 10.12: the milestone timeline comes right under the counts, the cards below it. */}
          <PortfolioRoadmap type={type} week={week} initialOpen={params.get('project')} />

          {shown.length === 0 && <p className="ph-sub">{t('No project matches this filter.')}</p>}

          <HealthSection rows={shown} />

          <ClientTeamSection rows={shown} showClient={type === 'external'} />

          <AttentionSection projects={shown.map((r) => ({ id: r.project_id, code: r.code, name: r.name, client: r.client_organisation?.name ?? null }))} />

          <BlockedTasksSection type={type} today={health.data.today} />
        </>
      )}
    </section>
  );
}

export function EditDialog({ title, error, busy, onSubmit, onClose, children }: { title: string; error: string; busy: boolean; onSubmit: () => void; onClose: () => void; children: ReactNode }) {
  const { t } = usePrefs();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit();
  };
  return (
    <div className="ph-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <form className="ph-dialog" role="dialog" aria-modal="true" aria-labelledby="ph-dlg-title" onSubmit={submit} noValidate>
        <header>
          <h3 id="ph-dlg-title">{t(title)}</h3>
          <button type="button" aria-label={t('Close')} onClick={onClose}>×</button>
        </header>
        {error && <div className="form-alert" role="alert">{error}</div>}
        {children}
        <footer>
          <button type="button" className="btn secondary" onClick={onClose}>{t('Cancel')}</button>
          <button type="submit" className="btn" disabled={busy}>{t(busy ? 'Saving…' : 'Save')}</button>
        </footer>
      </form>
    </div>
  );
}

const weekLabel = (iso: string, lang: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString(lang, { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });

/** "A, B and C. As of 10 Dec 2026, 44 tasks are open, 3 are on hold and 5 are past their due date." Tasks keep no history: always today's figures. */
function Summary({ names, summary, today, lang }: { names: string[]; summary: HealthSummary; today: string; lang: string }) {
  const { t } = usePrefs();
  const list = names.length > 1 ? `${names.slice(0, -1).join(', ')} ${t('and')} ${names[names.length - 1]}` : names[0];
  return (
    <p className="ph-summary">
      {list}. {t('As of')} <b>{weekLabel(today, lang)}</b>, <b>{summary.tasks.open}</b> {t('tasks are still open,')} <b>{summary.tasks.on_hold}</b>{' '}
      {t('are on hold and')} <b>{summary.tasks.past_due}</b> {t('are past their due date.')}
    </p>
  );
}
