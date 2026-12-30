import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { parseApiError } from '@/features/projects/projectsApi';
import { ApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { FilterSelect } from '@/shared/ui/FilterSelect';
import { useToast } from '@/shared/ui/Toast';
import { downloadPortfolioPdf, usePortfolioHealth, type HealthRow, type HealthSummary, type TypeFilter } from './portfolioHealthApi';
import { PortfolioRoadmap } from './PortfolioRoadmap';
import { ProgressStrip } from './ProgressStrip';
import { PeriodSelect } from './PeriodSelect';
import { defaultPeriod, localToday, parseDates, periodWindow, ticksOf } from './weeks';
import { AttentionSection } from './AttentionSection';
import { BlockedTasksSection } from './BlockedTasksSection';
import { ClientTeamSection } from './ClientTeamSection';
import './portfolioHealth.css';

type Filter = 'all' | 'needs_intervention' | 'needs_attention' | 'at_risk' | 'blocker' | 'no_developer' | 'stale';

/** The project filter with its counts. The numbers come from the server's summary, so they match the PDF; `external` = client tab only. */
const FILTERS: { key: Filter; label: string; external?: boolean; count: (s: HealthSummary) => number }[] = [
  { key: 'all', label: 'All projects', count: (s) => s.projects },
  { key: 'needs_intervention', label: 'Needs intervention', count: (s) => s.by_health.needs_intervention },
  { key: 'needs_attention', label: 'Needs attention', count: (s) => s.by_health.needs_attention },
  { key: 'at_risk', label: 'Client at risk', external: true, count: (s) => s.client_at_risk },
  { key: 'blocker', label: 'Blockers', count: (s) => s.blockers },
  { key: 'no_developer', label: 'No developer', count: (s) => s.no_developer },
  { key: 'stale', label: 'Out of date', count: (s) => s.stale_boards },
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
  const [type, setType] = useState<TypeFilter>('all');
  const today = localToday();
  const [period, setPeriod] = useState(defaultPeriod(today));
  const [filter, setFilter] = useState<Filter>('all');
  const [downloading, setDownloading] = useState(false);
  const health = usePortfolioHealth(type);
  const [params, setParams] = useSearchParams();
  // A week or own dates live in the URL (?start=&end=), so a reload or the Back button keeps them.
  const dates = parseDates(params.get('start'), params.get('end'));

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
  const filters = FILTERS.filter((f) => !f.external || type !== 'internal');

  const switchType = (next: TypeFilter) => {
    setType(next);
    setFilter('all');
  };
  const switchDates = (next: { from: string; to: string } | null) =>
    setParams((was) => {
      const now = new URLSearchParams(was);
      now.delete('start');
      now.delete('end');
      if (next) {
        now.set('start', next.from);
        now.set('end', next.to);
      }
      return now;
    }, { replace: true });
  const switchPeriod = (next: string) => {
    setPeriod(next);
    switchDates(null);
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
        <div className="ph-tools">
          <label className="ph-week">
            <span>{t('Project type')}</span>
            <select className="input" value={type} onChange={(e) => switchType(e.target.value as TypeFilter)}>
              <option value="all">{t('All projects')}</option>
              <option value="internal">{t('Internal Projects')}</option>
              <option value="external">{t('External Projects')}</option>
            </select>
          </label>
          {summary.projects > 0 && (
            <>
              <FilterSelect label="Filter projects" options={filters.map((f) => [f.key, f.label, f.count(summary)] as const)} value={filter} onChange={setFilter} />
              <PeriodSelect today={today} period={period} dates={dates} onPeriod={switchPeriod} onDates={switchDates} />
            </>
          )}
          <button type="button" className="btn secondary ph-pdf" disabled={downloading || summary.projects === 0} onClick={() => void download()}>
            {t(downloading ? 'Preparing PDF…' : 'Download PDF')}
          </button>
        </div>
      </div>

      {health.isError && <p className="form-alert" role="alert">{t('Could not refresh. The figures below may be out of date.')}</p>}

      {summary.projects === 0 ? (
        <EmptyState
          title={type === 'all' ? 'No projects' : type === 'internal' ? 'No internal projects' : 'No external projects'}
          text="Projects you lead (PM), your clients' projects (Account Manager) or all projects (Manager) appear here."
        />
      ) : (
        <>
          <Summary summary={summary} today={health.data.today} lang={lang} />

          {shown.length === 0 ? (
            <p className="ph-sub">{t('No project matches this filter.')}</p>
          ) : (
            <>
              {/* Tasks only for ranges short enough to tell them apart (up to ten weeks). Milestone links from other screens arrive as ?project=<id>: that row is opened. */}
              <PortfolioRoadmap type={type} dates={dates ?? periodWindow(period)} withTasks={dates !== null && ticksOf(dates).unit !== 'month'} rows={shown} highlight={params.get('project')} />
              <ProgressStrip rows={shown} today={health.data.today} />
            </>
          )}

          <div className="ph-card ph-folds">
            <ClientTeamSection rows={shown} showClient={type !== 'internal'} />
            <BlockedTasksSection key={type} type={type} today={health.data.today} />
            <AttentionSection projects={shown.map((r) => ({ id: r.project_id, code: r.code, name: r.name, client: r.client_organisation?.name ?? null }))} open={shown.reduce((n, r) => n + r.attention_items_open, 0)} />
          </div>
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

const dayLabel = (iso: string, lang: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString(lang, { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });

/** The verdict in one line, then "As of 10 Dec 2026, 44 tasks are open, 3 are on hold and 5 are past their due date." Tasks keep no history: always today's figures. */
function Summary({ summary, today, lang }: { summary: HealthSummary; today: string; lang: string }) {
  const { t } = usePrefs();
  const { needs_intervention: act, needs_attention: look } = summary.by_health;
  const first = act > 0 ? t(act === 1 ? '1 project needs intervention' : '{n} projects need intervention', { n: act }) : '';
  const second = look > 0 ? t(act > 0 ? (look === 1 ? '1 needs attention' : '{n} need attention') : look === 1 ? '1 project needs attention' : '{n} projects need attention', { n: look }) : '';
  const { open, on_hold, past_due } = summary.tasks;
  return (
    <div>
      <p className="ph-headline">{[first, second].filter(Boolean).join(', ') || t('All projects are on track')}</p>
      <p className="ph-summary">
        {t('As of')} <b>{dayLabel(today, lang)}</b>, <b>{open}</b> {t(open === 1 ? 'task is still open,' : 'tasks are still open,')} <b>{on_hold}</b>{' '}
        {t(on_hold === 1 ? 'is on hold and' : 'are on hold and')} <b>{past_due}</b> {t(past_due === 1 ? 'is past its due date.' : 'are past their due date.')}
      </p>
    </div>
  );
}
