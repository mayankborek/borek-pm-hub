import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '@/features/auth/AuthContext';
import { parseApiError } from '@/features/projects/projectsApi';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Pill } from '@/shared/ui/Pill';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useToast } from '@/shared/ui/Toast';
import {
  MAX_BLOCKER_NOTE,
  MAX_CLIENT_REASON,
  useBoards,
  useRoadmap,
  useTaskTotals,
  type RoadmapType,
  useSaveClientStatus,
  useSaveTeamBlocker,
  type BlockerStatus,
  type ClientStatus,
  type ClientStatusData,
  type ProjectRef,
  type TeamBlockerData,
} from './portfolioHealthApi';
import { AttentionCard } from './AttentionSection';
import { PortfolioRoadmap } from './PortfolioRoadmap';
import { localToday, mondayOf, weekOptions } from './weeks';
import { BLOCKER_STATUS, CLIENT_STATUS, ClientTeamSection, type Board, type HealthRow } from './ClientTeamSection';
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
 * Clickable counts filter the project list; a project opens to its client status, blockers and attention items.
 * Only the PM who leads a project edits its board: the server says so per project (`can_edit`), so everyone else sees it read-only.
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
  const [q, setQ] = useState('');
  // Milestone links from other screens arrive as ?project=<id>.
  const [params] = useSearchParams();
  const [open, setOpen] = useState<string | null>(params.get('project'));

  if (!user) return null;
  if (projects.isError) return <ErrorState title="We couldn’t load the projects" onRetry={() => void projects.refetch()} />;
  if (!projects.data) return <LoadingState title="Loading project health" />;

  const needle = q.trim().toLowerCase();
  const rows: Row[] = items
    .map((project, i) => ({ project, board: boards[i] }))
    .filter((r) => !needle || `${r.project.code} ${r.project.name}`.toLowerCase().includes(needle));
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

      <ClientTeamSection rows={items.map((project, i) => ({ project, board: boards[i] }))} />

      <PortfolioRoadmap type={type} week={week} initialOpen={params.get('project')} />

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

      <input type="search" className="input ph-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('Search by name or code')} aria-label={t('Search projects')} />

      {items.length === 0 ? (
        <EmptyState title="No projects yet" />
      ) : shown.length === 0 ? (
        <EmptyState title="Nothing matches" text="Choose another filter or search." />
      ) : (
        <ul className="ph-list">
          {shown.map((r) => (
            <ProjectRow key={r.project.id} row={r} expanded={open === r.project.id} onToggle={() => setOpen(open === r.project.id ? null : r.project.id)} />
          ))}
        </ul>
      )}
    </section>
  );
}

function ProjectRow({ row, expanded, onToggle }: { row: Row; expanded: boolean; onToggle: () => void }) {
  const { t } = usePrefs();
  const { project, board } = row;
  const client = board.client.data;
  const team = board.team.data;
  const failed = board.client.isError || board.team.isError;
  return (
    <li className={`ph-row${expanded ? ' open' : ''}`}>
      <button type="button" className="ph-row-head" aria-expanded={expanded} onClick={onToggle}>
        <span className="ph-row-name">
          <strong className="ph-name">{project.name}</strong>
          <span className="ph-sub">{project.code}</span>
        </span>
        {client && team ? (
          <span className="ph-row-pills">
            <Pill tone={CLIENT_STATUS[client.client_status].tone}>{t(CLIENT_STATUS[client.client_status].label)}</Pill>
            <Pill tone={BLOCKER_STATUS[team.blocker_status].tone}>{t(BLOCKER_STATUS[team.blocker_status].label)}</Pill>
            {team.no_developer && <Pill tone="risk">{t('No developer')}</Pill>}
          </span>
        ) : (
          <span className="ph-sub">{failed ? t('No access to this status board.') : t('Loading…')}</span>
        )}
        <span className="ph-chev" aria-hidden="true">{expanded ? '▾' : '▸'}</span>
      </button>
      {expanded && client && team && (
        <div className="ph-detail">
          <ClientCell projectId={project.id} data={client} />
          <BlockerCell projectId={project.id} data={team} />
          <AttentionCard project={project} />
        </div>
      )}
    </li>
  );
}

function Stamp({ at, by, stale }: { at: string | null; by: string | null; stale: boolean }) {
  const { t } = usePrefs();
  if (!at && !stale) return null;
  return (
    <span className="ph-sub">
      {at ? t('Updated {date} by {name}', { date: new Date(at).toLocaleDateString(), name: by ?? '' }) : null}
      {stale && <b className="ph-stale">{t('Stale')}</b>}
    </span>
  );
}

function StatusCell({ title, pill, text, stamp, canEdit, editLabel, onEdit }: { title: string; pill: ReactNode; text: string | null; stamp: ReactNode; canEdit: boolean; editLabel: string; onEdit: () => void }) {
  const { t } = usePrefs();
  return (
    <div className="ph-panel">
      <div className="ph-panel-head">
        <strong className="ph-name">{t(title)}</strong>
        {pill}
      </div>
      {text && <p className="ph-note">{text}</p>}
      {stamp}
      {canEdit && (
        <button type="button" className="ph-edit" onClick={onEdit}>
          {t(editLabel)}
        </button>
      )}
    </div>
  );
}

function ClientCell({ projectId, data }: { projectId: string; data: ClientStatusData }) {
  const { t } = usePrefs();
  const [editing, setEditing] = useState(false);
  const { label, tone } = CLIENT_STATUS[data.client_status];
  return (
    <>
      <StatusCell
        title="Client"
        pill={<Pill tone={tone}>{t(label)}</Pill>}
        text={data.client_reason}
        stamp={<Stamp at={data.updated_at} by={data.updated_by?.name ?? null} stale={data.stale} />}
        canEdit={data.can_edit}
        editLabel="Update client status"
        onEdit={() => setEditing(true)}
      />
      {editing && <ClientStatusDialog projectId={projectId} data={data} onClose={() => setEditing(false)} />}
    </>
  );
}

function BlockerCell({ projectId, data }: { projectId: string; data: TeamBlockerData }) {
  const { t } = usePrefs();
  const [editing, setEditing] = useState(false);
  const { label, tone } = BLOCKER_STATUS[data.blocker_status];
  return (
    <>
      <StatusCell
        title="Blockers"
        pill={<Pill tone={tone}>{t(label)}</Pill>}
        text={data.blocker_note}
        stamp={<Stamp at={data.updated_at} by={data.updated_by?.name ?? null} stale={data.stale} />}
        canEdit={data.can_edit}
        editLabel="Update blockers"
        onEdit={() => setEditing(true)}
      />
      {editing && <TeamBlockerDialog projectId={projectId} data={data} onClose={() => setEditing(false)} />}
    </>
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

function ClientStatusDialog({ projectId, data, onClose }: { projectId: string; data: ClientStatusData; onClose: () => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const save = useSaveClientStatus(projectId);
  const [status, setStatus] = useState<ClientStatus>(data.client_status);
  const [reason, setReason] = useState(data.client_reason ?? '');
  const [error, setError] = useState('');

  // `data.version` is read at submit time: after a 409 the board is read again and a second try uses the new one.
  const submit = () =>
    save.mutate(
      { version: data.version, input: { client_status: status, client_reason: reason.trim() || null } },
      {
        onSuccess: () => {
          toast.success(t('Client status saved'));
          onClose();
        },
        onError: (err) => setError(parseApiError(err).message),
      },
    );

  return (
    <EditDialog title="Update client status" error={error} busy={save.isPending} onSubmit={submit} onClose={onClose}>
      <div className="field">
        <label htmlFor="ph-client-status">{t('Status')}</label>
        <select id="ph-client-status" className="input" value={status} onChange={(e) => setStatus(e.target.value as ClientStatus)}>
          {(Object.keys(CLIENT_STATUS) as ClientStatus[]).map((s) => (
            <option key={s} value={s}>{t(CLIENT_STATUS[s].label)}</option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="ph-client-reason">{t('Reason')}</label>
        <textarea id="ph-client-reason" className="input" rows={3} maxLength={MAX_CLIENT_REASON} value={reason} onChange={(e) => setReason(e.target.value)} />
        <small className="ph-sub">{reason.length}/{MAX_CLIENT_REASON}</small>
      </div>
    </EditDialog>
  );
}

function TeamBlockerDialog({ projectId, data, onClose }: { projectId: string; data: TeamBlockerData; onClose: () => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const save = useSaveTeamBlocker(projectId);
  const [status, setStatus] = useState<BlockerStatus>(data.blocker_status);
  const [note, setNote] = useState(data.blocker_note ?? '');
  const [error, setError] = useState('');

  const submit = () =>
    save.mutate(
      { version: data.version, input: { blocker_status: status, blocker_note: note.trim() || null } },
      {
        onSuccess: () => {
          toast.success(t('Blocker status saved'));
          onClose();
        },
        onError: (err) => setError(parseApiError(err).message),
      },
    );

  return (
    <EditDialog title="Update blockers" error={error} busy={save.isPending} onSubmit={submit} onClose={onClose}>
      <div className="field">
        <label htmlFor="ph-blocker-status">{t('Status')}</label>
        <select id="ph-blocker-status" className="input" value={status} onChange={(e) => setStatus(e.target.value as BlockerStatus)}>
          {(Object.keys(BLOCKER_STATUS) as BlockerStatus[]).map((s) => (
            <option key={s} value={s}>{t(BLOCKER_STATUS[s].label)}</option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="ph-blocker-note">{t('Note')}</label>
        <textarea id="ph-blocker-note" className="input" rows={4} maxLength={MAX_BLOCKER_NOTE} value={note} onChange={(e) => setNote(e.target.value)} />
        <small className="ph-sub">{note.length}/{MAX_BLOCKER_NOTE}</small>
      </div>
    </EditDialog>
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
