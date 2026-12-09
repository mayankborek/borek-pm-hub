import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import {
  useBoards,
  useRoadmap,
  useTaskTotals,
  type RoadmapType,
  type ProjectRef,
} from './portfolioHealthApi';
import { PortfolioRoadmap } from './PortfolioRoadmap';
import { localToday, mondayOf, weekOptions } from './weeks';
import { AttentionSection } from './AttentionSection';
import { ClientTeamSection,type Board, type HealthRow } from './ClientTeamSection';
import './portfolioHealth.css';

type Filter = 'all' | 'at_risk' | 'blocker' | 'no_developer' | 'stale';
const FILTERS: { key: Filter; label: string; warn: boolean }[] = [
  { key: 'all', label: 'All projects', warn: false },
  { key: 'at_risk', label: 'Client at risk', warn: true },
  { key: 'blocker', label: 'Blockers', warn: true },
  { key: 'no_developer', label: 'No developer', warn: true },
  { key: 'stale', label: 'Stale', warn: true },
];

type Row = HealthRow;

const matchesFilter = (b: Board, f: Filter) => {
  const c = b.client.data;
  const t = b.team.data;
  if (f === 'all') return true;
  if (f === 'at_risk') return c?.client_status === 'at_risk';
  if (f === 'blocker') return t?.blocker_status === 'blocker';
  if (f === 'no_developer') return !!t?.no_developer;
  return !!c?.stale || !!t?.stale;
};

/**
 * Project Health, shared by the PM, Manager and Account Manager shells (each mounts it at its own URL).
 * Clickable counts filter the projects shown in the client and team sections.
 */
export function PortfolioHealthPage() {
  const { user } = useAuth();
  const { t, lang } = usePrefs();
  // The roadmap lists exactly the projects this role may see (Manager all, Account Manager their clients', PM the ones they lead).
  const [type, setType] = useState<RoadmapType>('internal');
  const today = localToday();
  const [week, setWeek] = useState(mondayOf(today));
  const projects = useRoadmap({ type });
  const items = useMemo<ProjectRef[]>(() => (projects.data?.projects ?? []).map((l) => ({ id: l.project_id, code: l.code, name: l.name, client: l.client_organisation?.name ?? null })), [projects.data]);
  const boards = useBoards(items.map((p) => p.id));
  const totals = useTaskTotals(items.map((p) => p.id));
  const [filter, setFilter] = useState<Filter>('all');
  // Milestone links from other screens arrive as ?project=<id>.
  const [params] = useSearchParams();

  if (!user) return null;
  if (projects.isError) return <ErrorState title="We couldn’t load the projects" onRetry={() => void projects.refetch()} />;
  if (!projects.data) return <LoadingState title="Loading project health" />;

  const rows: Row[] = items.map((project, i) => ({ project, board: boards[i] }));
  const count = (f: Filter) => rows.filter((r) => matchesFilter(r.board, f)).length;
  const shown = rows.filter((r) => matchesFilter(r.board, filter));

  return (
    <section className="ph">
      <h1 className="page-title">{t('Project Health')}</h1>

      <div className="ph-tabrow">
        <div className="ph-tabs" role="tablist" aria-label={t('Project type')}>
          {(['internal', 'external'] as const).map((k) => (
            <button key={k} type="button" role="tab" aria-selected={type === k} className={type === k ? 'on' : undefined} onClick={() => setType(k)}>
              {t(k === 'internal' ? 'Internal Projects' : 'External Projects')}
            </button>
          ))}
        </div>
        <label className="ph-week">
          <span>{t('Week')}</span>
          <select className="input" value={week} onChange={(e) => setWeek(e.target.value)}>
            {weekOptions(today).map((m) => (
              <option key={m} value={m}>{t('Week of {date}', { date: weekLabel(m, lang) })}</option>
            ))}
          </select>
        </label>
      </div>

      <Summary names={items.map((p) => p.name)} week={week} lang={lang} totals={totals} />

      <div className="ph-kpis" role="group" aria-label={t('Filter projects')}>
        {FILTERS.map((f) => {
          const n = count(f.key);
          return (
            <button key={f.key} type="button" className={`ph-kpi${filter === f.key ? ' on' : ''}`} aria-pressed={filter === f.key} onClick={() => setFilter(f.key)}>
              <strong className={f.warn && n > 0 ? 'ph-kpi-warn' : undefined}>{n}</strong>
              <span>{t(f.label)}</span>
            </button>
          );
        })}
      </div>

      <ClientTeamSection rows={shown} showClient={type === 'external'} />

      <AttentionSection projects={shown.map((r) => r.project)} />

      <PortfolioRoadmap type={type} week={week} initialOpen={params.get('project')} />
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

/** "A, B and C, from the update for the week of 30 Nov 2026. Across the projects 44 tasks are still open, ..." worked out from the visible projects. */
function Summary({ names, week, lang, totals }: { names: string[]; week: string; lang: string; totals: ReturnType<typeof useTaskTotals> }) {
  const { t } = usePrefs();
  if (names.length === 0) return null;
  const list = names.length > 1 ? `${names.slice(0, -1).join(', ')} ${t('and')} ${names[names.length - 1]}` : names[0];
  const today = localToday();
  return (
    <p className="ph-summary">
      {list}, {t('from the update for the week of')} <b>{weekLabel(week, lang)}</b>.{' '}
      {totals ? (
        <>
          {t('Across the projects')} <b>{totals.open}</b> {t('tasks are still open,')} <b>{totals.onHold}</b> {t('are on hold and')} <b>{totals.overdue}</b> {t('are past their due date.')}
        </>
      ) : (
        t('Counting tasks…')
      )}
      {mondayOf(today) !== week && <span className="ph-summary-note"> {t('Task counts are as of today: tasks keep no weekly history.')}</span>}
    </p>
  );
}
