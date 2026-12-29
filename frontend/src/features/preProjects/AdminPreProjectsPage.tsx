import { useState } from 'react';
import { useLocation } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { paths } from '@/app/routes';
import { Tabs } from '@/features/admin/AdminUi';
import { api, describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { PreProjectList } from './PreProjectsPages';
import '@/features/tasks/myWork.css';
import '@/features/dashboard/pmList.css';
import '@/features/admin/adminList.css';
import './preProjects.css';
import './pmPreProjects.css';
import './adminPreProjects.css';

/** Administrator: every Pre-Project to read, and (#settings) the dropdown values used on them. */
export function AdminPreProjectsPage() {
  const { t } = usePrefs();
  const settings = useLocation().hash === '#settings';
  return (
    <main className="bf-content admin-list pm-list pm-pre-list">
      <div className="bf-head"><h1>{t('Pre-Projects')}</h1></div>
      <Tabs
        items={[
          { to: paths.adminPreProjects, label: 'Overview', on: !settings },
          { to: `${paths.adminPreProjects}#settings`, label: 'Settings', on: settings },
        ]}
      />
      {settings ? <PreProjectSettings /> : <PreProjectList />}
    </main>
  );
}

// --- Settings: the dropdown values. Who sees and edits Pre-Projects is in role access -----------

interface PicklistValue { id: string | null; value: string; is_active: boolean; version: number | null }
interface Picklist { key: string; values: PicklistValue[] }

/** The three lists, and the built-in values the server uses while a list is empty. */
const LISTS = [
  { key: 'pre_project_type', title: 'Project types', hint: 'How the work is paid for.', start: ['Fixed price', 'Time and material', 'Retainer'] },
  { key: 'pre_project_size', title: 'Size tiers', hint: 'How big the project is expected to be.', start: ['S', 'M', 'L', 'XL'] },
  { key: 'pre_project_status', title: 'Statuses', hint: 'New Pre-Projects start with the first one.', start: ['New', 'Qualified', 'Offer in preparation', 'Offer sent', 'Won', 'Lost'] },
];

function PreProjectSettings() {
  const { t } = usePrefs();
  const lists = useQuery({ queryKey: ['picklists', 'admin'], queryFn: () => api<Picklist[]>('/picklists') });
  return (
    <>
      {lists.isError && (
        <p className="bf-error" role="alert">
          {describeApiError(lists.error, t('We couldn’t load the lists'))}{' '}
          <button type="button" className="bf-link" onClick={() => void lists.refetch()}>{t('Retry')}</button>
        </p>
      )}
      {lists.isPending && <p className="pre-settings-note" role="status">{t('Loading…')}</p>}
      {lists.data && (
        <div className="pre-settings">
          {LISTS.map((l) => <ValueList key={l.key} list={l} saved={lists.data.find((x) => x.key === l.key)?.values ?? []} />)}
        </div>
      )}
    </>
  );
}

function ValueList({ list, saved }: { list: (typeof LISTS)[number]; saved: PicklistValue[] }) {
  const { t } = usePrefs();
  const toast = useToast();
  const qc = useQueryClient();
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const values: PicklistValue[] = saved.length ? saved : list.start.map((value) => ({ id: null, value, is_active: true, version: null }));
  const visible = values.filter((v) => v.is_active).length;
  const name = draft.trim();
  const duplicate = values.some((v) => v.value.toLowerCase() === name.toLowerCase());

  const post = (value: string) => api<PicklistValue>(`/admin/picklists/${list.key}/values`, { method: 'POST', body: JSON.stringify({ value }) });
  /** The first saved value replaces the built-in ones, so those are saved first: none disappears by surprise. */
  const saveBuiltIn = async () => {
    if (saved.length) return saved;
    const created: PicklistValue[] = [];
    for (const value of list.start) created.push(await post(value));
    return created;
  };
  const run = async (work: () => Promise<unknown>, failed: string) => {
    setBusy(true);
    try {
      await work();
    } catch (e) {
      toast.error(describeApiError(e, t(failed)));
    } finally {
      await Promise.all([qc.invalidateQueries({ queryKey: ['picklists'] }), qc.invalidateQueries({ queryKey: ['pre-projects', 'options'] })]);
      setBusy(false);
    }
  };
  const add = () =>
    run(async () => {
      await saveBuiltIn();
      await post(name);
      setDraft('');
    }, 'The value could not be added.');
  const toggle = (v: PicklistValue) =>
    run(async () => {
      const row = (await saveBuiltIn()).find((x) => x.value === v.value);
      if (row) await api(`/admin/picklists/${list.key}/values/${row.id}`, { method: 'PATCH', body: JSON.stringify({ version: row.version, is_active: !v.is_active }) });
    }, 'The value could not be changed.');

  return (
    <section className="workdesk-list pre-values" aria-label={t(list.title)} aria-busy={busy}>
      <header>
        <h2>{t(list.title)}</h2>
        <p>{t(list.hint)}</p>
      </header>
      <ul>
        {values.map((v) => {
          const last = v.is_active && visible === 1;
          return (
            <li key={v.value} className={v.is_active ? undefined : 'is-off'}>
              <span>{v.value}{!v.is_active && <small>{t('Hidden')}</small>}</span>
              <button type="button" className="bf-link" disabled={busy || last} title={last ? t('At least one has to stay visible.') : undefined} aria-label={`${t(v.is_active ? 'Hide' : 'Show')}: ${v.value}`} onClick={() => void toggle(v)}>
                {t(v.is_active ? 'Hide' : 'Show')}
              </button>
            </li>
          );
        })}
      </ul>
      <form onSubmit={(e) => { e.preventDefault(); if (name && !duplicate && !busy) void add(); }}>
        <input className="bf-input" placeholder={t('New value')} aria-label={`${t('New value')}: ${t(list.title)}`} value={draft} maxLength={100} onChange={(e) => setDraft(e.target.value)} />
        <button type="submit" className="bf-btn" disabled={!name || duplicate || busy}>{t('Add')}</button>
        {name && duplicate && <p role="alert">{t('This list already has that value.')}</p>}
      </form>
    </section>
  );
}
