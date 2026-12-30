import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { useBlocker } from 'react-router-dom';
import { useOrganisations } from '@/features/admin/organisationsApi';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useToast } from '@/shared/ui/Toast';
import { codeOf, detailsOf, fieldText, offerProblem, shortText } from './offerTexts';
import { useOfferMutations, usePreProjectOptions, type Offer, type OfferDraftContent, type OfferEdit, type Person } from './preProjectsApi';

/** Inputs hold text; '' is what the server calls null. `id` names a row while it is edited. */
interface PhaseRow { id: string; saved: number | null; name: string; start_date: string; end_date: string; description: string }
/** `phase`: the row of the phase, so a renamed phase keeps its milestones. `lost`: a name that is not in the list. */
interface MilestoneRow { id: string; saved: number | null; title: string; phase: string; lost: string; due_date: string; deliverable: string }
interface ContactRow { id: string; name: string; role: string }
interface Form {
  project_name: string; client: string; summary: string; description: string; start_date: string; end_date: string;
  client_organisation_id: string; account_manager_id: string;
  phases: PhaseRow[]; milestones: MilestoneRow[]; client_contacts: ContactRow[];
}
const TEXTS = ['project_name', 'client', 'summary', 'description', 'start_date', 'end_date', 'client_organisation_id', 'account_manager_id'] as const;
type List = 'phases' | 'milestones' | 'client_contacts';

const lower = (s: string | null) => (s ?? '').toLowerCase();
const orNull = (s: string) => s.trim() || null;
const changed = (a: unknown, b: unknown) => JSON.stringify(a) !== JSON.stringify(b);

function formOf(offer: Offer, d: OfferDraftContent): Form {
  const phases = d.phases.map((p, i) => ({ id: `p${i}`, saved: i, name: p.name, start_date: p.start_date ?? '', end_date: p.end_date ?? '', description: p.description ?? '' }));
  return {
    project_name: d.project_name ?? '', client: d.client ?? '', summary: d.summary ?? '', description: d.description ?? '', start_date: d.start_date ?? '', end_date: d.end_date ?? '',
    client_organisation_id: offer.assignment?.client_organisation?.id ?? '', account_manager_id: offer.assignment?.account_manager?.id ?? '',
    phases,
    milestones: d.milestones.map((m, i) => {
      const phase = m.phase ? (phases.find((p) => lower(p.name) === lower(m.phase))?.id ?? '') : '';
      return { id: `m${i}`, saved: i, title: m.title, phase, lost: phase ? '' : (m.phase ?? ''), due_date: m.due_date ?? '', deliverable: m.deliverable ?? '' };
    }),
    client_contacts: d.client_contacts.map((c, i) => ({ id: `c${i}`, name: c.name, role: c.role ?? '' })),
  };
}

/** Only what was changed. A list goes as a whole, blank rows too: the server drops them, and its answer counts the same rows. */
function changesOf(start: Form, f: Form): Omit<OfferEdit, 'version'> {
  const out: Omit<OfferEdit, 'version'> = {};
  for (const name of TEXTS) if (f[name] !== start[name]) out[name] = orNull(f[name]);
  if (changed(f.phases, start.phases)) out.phases = f.phases.map((p) => ({ saved_index: p.saved, name: p.name.trim(), start_date: p.start_date || null, end_date: p.end_date || null, description: orNull(p.description) }));
  // A renamed phase alone is enough for the server to move its milestones, unless two had that name before.
  const twice = new Set(start.phases.map((p) => lower(p.name))).size < start.phases.length;
  if (changed(f.milestones, start.milestones) || (out.phases && twice)) {
    out.milestones = f.milestones.map((m) => ({ saved_index: m.saved, title: m.title.trim(), phase: orNull(f.phases.find((p) => p.id === m.phase)?.name ?? m.lost), due_date: m.due_date || null, deliverable: orNull(m.deliverable) }));
  }
  if (changed(f.client_contacts, start.client_contacts)) out.client_contacts = f.client_contacts.map((c) => ({ name: c.name.trim(), role: orNull(c.role) }));
  return out;
}

const NOT_SAVED = 'Your changes could not be saved. They are still here; try again.';
const SAVE_PROBLEMS: Record<string, string> = {
  VERSION_CONFLICT: 'Someone else changed this offer in the meantime. Your changes are not saved. Copy what you still need, then load the current offer.',
  OFFER_LOCKED: 'This offer was sent in the meantime and can’t be changed any more. Your changes are not saved.',
  OFFER_NOT_READ: 'This offer is being read again and can’t be changed now. Your changes are not saved.',
  VALIDATION_ERROR: 'Check the marked fields. Nothing is saved yet.',
};
/** Saving again would end the same way: only the current offer helps. */
const OUTDATED = ['VERSION_CONFLICT', 'OFFER_LOCKED', 'OFFER_NOT_READ'];

/**
 * Both cards of the review as one form (CR 1). It edits the offer it was opened with: whatever arrives from the server
 * meanwhile does not touch the inputs, and saving with an old version is refused.
 */
export function OfferEditForm({ recordId, offer: current, draft: currentDraft, section, page, onClose }: {
  recordId: string;
  offer: Offer;
  draft: OfferDraftContent;
  section: 'project' | 'plan';
  /** The link to the page an item was found on. */
  page: (n: number | null, name: string) => ReactNode;
  onClose: () => void;
}) {
  const { t } = usePrefs();
  const toast = useToast();
  const { edit } = useOfferMutations(recordId);
  const [{ offer, draft, start }] = useState(() => ({ offer: current, draft: currentDraft, start: formOf(current, currentDraft) }));
  const [f, setF] = useState(start);
  /** By field, or `row.field`. First what keeps the saved offer from being sent. */
  const [errors, setErrors] = useState<Record<string, string>>(() => errorsOf(offer.send_check?.issues ?? [], start));
  const [problem, setProblem] = useState<{ text: string; outdated: boolean; marked?: boolean } | null>(null);
  const form = useRef<HTMLFormElement>(null);
  const saving = useRef(false);
  const added = useRef(0);
  /** What takes the focus as soon as it is on screen and can be used: the inputs are off while saving. */
  const focusNext = useRef<string | null>(null);
  useEffect(() => {
    const target = focusNext.current && !edit.isPending && form.current?.querySelector<HTMLElement>(focusNext.current);
    if (!target) return;
    focusNext.current = null;
    target.focus();
  });
  const dirty = changed(f, start);
  const leave = () => !dirty || window.confirm(t('Discard your changes? They are not saved.'));

  useBlocker(() => !leave());
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);
  useEffect(() => {
    const target = form.current?.querySelector<HTMLElement>(`[data-section=${section}]`);
    target?.scrollIntoView({ block: 'nearest' });
    target?.focus({ preventScroll: true });
  }, [section]);

  const without = (...keys: string[]) => setErrors((old) => Object.fromEntries(Object.entries(old).filter(([k]) => !keys.includes(k))));
  const withoutRow = (id: string) => setErrors((old) => Object.fromEntries(Object.entries(old).filter(([k]) => !k.startsWith(`${id}.`))));
  const set = (patch: Partial<Form>) => {
    setF((old) => ({ ...old, ...patch }));
    if (patch.project_name !== undefined && !patch.project_name.trim()) return; // still missing
    without(...Object.keys(patch), ...('start_date' in patch ? ['end_date'] : []));
  };
  const setRow = (list: List, id: string, patch: object) => {
    setF((old) => ({ ...old, [list]: old[list].map((r) => (r.id === id ? { ...r, ...patch } : r)) }));
    const row = { ...f[list].find((r) => r.id === id), ...patch } as Record<string, string>;
    // A row without a name is dropped, so nothing in it is wrong.
    if (list !== 'client_contacts' && !(row.name ?? row.title).trim()) return withoutRow(id);
    // A date stays marked while it is missing; an end is measured against the start, so either one settles both.
    const dates = ['start_date', 'end_date', 'due_date'];
    const settled = Object.keys(patch).some((k) => dates.includes(k)) ? dates.filter((k) => row[k]) : [];
    without(...[...Object.keys(patch).filter((k) => !dates.includes(k)), ...settled].map((k) => `${id}.${k}`));
  };
  const add = (list: List, row: object) => {
    const id = `new${added.current++}`;
    setF((old) => ({ ...old, [list]: [...old[list], { id, saved: null, ...row }] }));
    focusNext.current = `[data-row=${id}] input`;
  };
  const remove = (list: List, id: string) => {
    // The next row, or the add button, takes the focus, so the keyboard stays where it was.
    const row = form.current?.querySelector(`[data-row=${id}]`);
    const next = (row?.nextElementSibling ?? row?.previousElementSibling)?.querySelector<HTMLElement>('input') ?? form.current?.querySelector<HTMLElement>(`[data-add=${list}]`);
    setF((old) => ({
      ...old,
      [list]: old[list].filter((r) => r.id !== id),
      ...(list === 'phases' && { milestones: old.milestones.map((m) => (m.phase === id ? { ...m, phase: '' } : m)) }),
    }));
    withoutRow(id);
    next?.focus();
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (saving.current) return;
    // A half-typed date reads as empty: it must not clear the saved one.
    const half = [...form.current!.querySelectorAll<HTMLInputElement>('input[type=date]')].find((i) => i.validity.badInput);
    if (half) {
      setProblem({ text: t('Complete the date or clear it.'), outdated: false });
      half.focus();
      return;
    }
    // What AI left open has to be completed also when nothing was changed: the server says what.
    if (!dirty && offer.send_check?.ready !== false) return onClose();
    saving.current = true;
    setProblem(null);
    edit.mutate({ version: offer.version, ...changesOf(start, f) }, {
      onSuccess: () => {
        if (dirty) toast.success(t('Changes saved.'));
        onClose();
      },
      onError: (err) => {
        const marked = errorsOf(detailsOf(err), f);
        if (codeOf(err) === 'VALIDATION_ERROR') setErrors(marked);
        const none = codeOf(err) === 'VALIDATION_ERROR' && !Object.keys(marked).length;
        setProblem({ text: none ? t(NOT_SAVED) : offerProblem(err, SAVE_PROBLEMS, NOT_SAVED), outdated: OUTDATED.includes(codeOf(err) ?? ''), marked: !!Object.keys(marked).length });
        focusNext.current = Object.keys(marked).length ? '[aria-invalid=true]' : '.offer-problem';
      },
      onSettled: () => { saving.current = false; },
    });
  };

  const mark = (key: string, described = key) => ({ 'aria-invalid': !!errors[key] || undefined, 'aria-describedby': errors[key] ? `offer-error-${described}` : undefined });
  const note = (key: string) => errors[key] && <span className="offer-flag" id={`offer-error-${key}`}>{t(errors[key])}</span>;
  const text = (key: 'project_name' | 'client', label: string) => (
    <div id={`offer-${key}`} tabIndex={-1}><label>{t(label)}<input className="input" value={f[key]} maxLength={200} {...mark(key)} onChange={(e) => set({ [key]: e.target.value })} /></label>{note(key)}</div>
  );
  const day = (key: 'start_date' | 'end_date', label: string) => (
    <div id={`offer-${key}`} tabIndex={-1}><label>{t(label)}<input className="input" type="date" value={f[key]} {...mark(key)} onChange={(e) => set({ [key]: e.target.value })} /></label>{note(key)}</div>
  );
  const long = (key: 'summary' | 'description', label: string, rows: number) => (
    <div id={`offer-${key}`} tabIndex={-1}><label>{t(label)}<textarea className="input" rows={rows} value={f[key]} maxLength={20000} {...mark(key)} onChange={(e) => set({ [key]: e.target.value })} /></label>{note(key)}</div>
  );
  const cell = (list: List, id: string, name: string, label: string, value: string, more: { type?: 'date' } = {}) => (
    <div className={`is-${name}`}><label><span>{t(label)}</span><input className="input" type={more.type ?? 'text'} value={value} maxLength={more.type ? undefined : 200} {...mark(`${id}.${name}`, more.type && `${id}.dates`)} onChange={(e) => setRow(list, id, { [name]: e.target.value })} /></label>{!more.type && note(`${id}.${name}`)}</div>
  );
  /** The dates of a row share one sentence, which needs the width of the row. */
  const datesNote = (id: string) => {
    const text = errors[`${id}.start_date`] ?? errors[`${id}.end_date`] ?? errors[`${id}.due_date`];
    return text && <p className="is-error" id={`offer-error-${id}.dates`}><span className="offer-flag">{t(text)}</span></p>;
  };
  const drop = (list: List, id: string, name: string) => <button type="button" className="offer-drop-row" aria-label={name ? t('Remove {name}', { name }) : t('Remove')} title={t('Remove')} onClick={() => remove(list, id)}>×</button>;
  const phaseName = (p: PhaseRow) => p.name.trim() || t('Phase without a name');

  return (
    <form ref={form} className="offer-main offer-edit pp-form" aria-label={t('Edit the offer')} onSubmit={submit} noValidate>
      <fieldset disabled={edit.isPending}>
        <section className="pp-card" aria-labelledby="offer-edit-project">
          <h2 id="offer-edit-project" data-section="project" tabIndex={-1}>{t('Project details')}</h2>
          {text('project_name', 'Project name')}
          <div className="pp-grid">
            {text('client', 'Client (legal name)')}
            <ClientField offer={offer} value={f.client_organisation_id} mark={mark('client_organisation_id')} onChange={(id) => set({ client_organisation_id: id })}>{note('client_organisation_id')}</ClientField>
          </div>
          <AccountManagerField offer={offer} form={f} mark={mark('account_manager_id')} onChange={(id) => set({ account_manager_id: id })}>{note('account_manager_id')}</AccountManagerField>
          <div className="pp-grid">{day('start_date', 'Start')}{day('end_date', 'End')}</div>
          {long('summary', 'Short summary', 3)}
          {long('description', 'Description', 6)}
        </section>

        <section className="pp-card" aria-labelledby="offer-edit-plan">
          <div>
            <h2 id="offer-edit-plan" data-section="plan" tabIndex={-1}>{t('Plan from the offer')}</h2>
            <p className="pp-muted">{t('Rows without a name are not saved. Milestones are sorted by their due date.')}</p>
          </div>
          <h3>{t('Phases')}</h3>
          {f.phases.length > 0 && (
            <ul className="offer-rows">
              {f.phases.map((p) => (
                <li key={p.id} className="offer-row" data-row={p.id} id={p.saved === null ? undefined : `offer-phases-${p.saved}`} tabIndex={-1}>
                  {cell('phases', p.id, 'name', 'Phase', p.name)}
                  {cell('phases', p.id, 'start_date', 'Start', p.start_date, { type: 'date' })}
                  {cell('phases', p.id, 'end_date', 'End', p.end_date, { type: 'date' })}
                  {drop('phases', p.id, p.name)}
                  {datesNote(p.id)}
                  <div className="is-wide"><input className="input" aria-label={t('Description')} placeholder={t('Description')} value={p.description} maxLength={2000} {...mark(`${p.id}.description`)} onChange={(e) => setRow('phases', p.id, { description: e.target.value })} />{note(`${p.id}.description`)}</div>
                  <Page saved={p.saved}>{p.saved !== null && page(draft.phases[p.saved].page, draft.phases[p.saved].name)}</Page>
                </li>
              ))}
            </ul>
          )}
          <button type="button" className="pp-link offer-add" data-add="phases" onClick={() => add('phases', { name: '', start_date: '', end_date: '', description: '' })}>+ {t('Add phase')}</button>

          <h3>{t('Milestones')}</h3>
          {f.milestones.length > 0 && (
            <ul className="offer-rows">
              {f.milestones.map((m) => (
                <li key={m.id} className="offer-row is-milestone" data-row={m.id} id={m.saved === null ? undefined : `offer-milestones-${m.saved}`} tabIndex={-1}>
                  {cell('milestones', m.id, 'title', 'Milestone', m.title)}
                  {cell('milestones', m.id, 'due_date', 'Due', m.due_date, { type: 'date' })}
                  <div className="is-phase">
                    <label><span>{t('Phase')}</span>
                      <select className="input" value={m.phase || (m.lost && 'lost')} {...mark(`${m.id}.phase`)} onChange={(e) => setRow('milestones', m.id, { phase: e.target.value === 'lost' ? '' : e.target.value, ...(e.target.value !== 'lost' && { lost: '' }) })}>
                        <option value="">{t('No phase')}</option>
                        {m.lost && <option value="lost">{t('{name} (not in the list)', { name: m.lost })}</option>}
                        {f.phases.map((p) => <option key={p.id} value={p.id}>{phaseName(p)}</option>)}
                      </select>
                    </label>
                    {note(`${m.id}.phase`)}
                  </div>
                  {drop('milestones', m.id, m.title)}
                  {datesNote(m.id)}
                  <div className="is-wide"><input className="input" aria-label={t('Acceptance criterion')} placeholder={t('Acceptance criterion')} value={m.deliverable} maxLength={2000} {...mark(`${m.id}.deliverable`)} onChange={(e) => setRow('milestones', m.id, { deliverable: e.target.value })} />{note(`${m.id}.deliverable`)}</div>
                  <Page saved={m.saved}>{m.saved !== null && page(draft.milestones[m.saved].page, draft.milestones[m.saved].title)}</Page>
                </li>
              ))}
            </ul>
          )}
          <button type="button" className="pp-link offer-add" data-add="milestones" onClick={() => add('milestones', { title: '', phase: '', lost: '', due_date: '', deliverable: '' })}>+ {t('Add milestone')}</button>
        </section>

        <section className="pp-card" aria-labelledby="offer-edit-contacts">
          <h2 id="offer-edit-contacts">{t('Client contacts')}</h2>
          {f.client_contacts.length > 0 && (
            <ul className="offer-rows">
              {f.client_contacts.map((c) => (
                <li key={c.id} className="offer-row is-contact" data-row={c.id}>
                  {cell('client_contacts', c.id, 'name', 'Name', c.name)}
                  {cell('client_contacts', c.id, 'role', 'Role', c.role)}
                  {drop('client_contacts', c.id, c.name)}
                </li>
              ))}
            </ul>
          )}
          <button type="button" className="pp-link offer-add" data-add="client_contacts" onClick={() => add('client_contacts', { name: '', role: '' })}>+ {t('Add contact')}</button>
        </section>

        <div className="pp-card offer-savebar">
          {problem && (!problem.marked || Object.keys(errors).length > 0) && (
            <div className="offer-issues offer-problem" role="alert" tabIndex={-1}>
              <p>{problem.text}</p>
              {problem.outdated && <button type="button" className="pp-link" onClick={() => leave() && onClose()}>{t('Load the current offer')}</button>}
            </div>
          )}
          <div className="pp-actions pp-left">
            <button type="submit" className="btn" disabled={problem?.outdated}>{t(edit.isPending ? 'Saving…' : 'Save changes')}</button>
            <button type="button" className="btn secondary" onClick={() => leave() && onClose()}>{t('Cancel')}</button>
            {dirty && !edit.isPending && <span className="pp-muted">{t('Not saved yet')}</span>}
          </div>
        </div>
      </fieldset>
    </form>
  );
}

/** `phases.2.end_date` of the server is a field of the third row. */
function errorsOf(found: { field: string; issue: string }[], f: Form): Record<string, string> {
  return Object.fromEntries(found.flatMap((i) => {
    const [list, n, name] = i.field.split('.');
    const rows = list === 'phases' || list === 'milestones' || list === 'client_contacts' ? f[list] : null;
    const key = rows ? rows[Number(n)] && name && `${rows[Number(n)].id}.${name}` : i.field in f && i.field;
    return key ? [[key, fieldText(i)]] : [];
  }));
}

function Page({ saved, children }: { saved: number | null; children: ReactNode }) {
  const { t } = usePrefs();
  return <div className="is-page">{saved === null ? <span className="offer-absent">{t('New')}</span> : children}</div>;
}

type Mark = { 'aria-invalid'?: boolean; 'aria-describedby'?: string };

/** The existing client the offer belongs to. The legal name in the offer stays as it is. */
function ClientField({ offer, value, mark, onChange, children }: { offer: Offer; value: string; mark: Mark; onChange: (id: string) => void; children: ReactNode }) {
  const { t } = usePrefs();
  const clients = useOrganisations();
  const list = clients.data?.items ?? [];
  const linked = offer.assignment?.client_organisation;
  const known = linked && !list.some((o) => o.id === linked.id) ? [linked, ...list] : list;
  const warning = offer.send_check?.warnings.find((w) => w.field === 'client_organisation_id');
  return (
    <div id="offer-client_organisation_id" tabIndex={-1}>
      <label>{t('Client organisation')}
        <select className="input" value={value} {...mark} onChange={(e) => onChange(e.target.value)}>
          <option value="">{t('No existing client selected')}</option>
          {known.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
        </select>
      </label>
      {children}
      {clients.isError && <p className="pp-muted">{t('The clients could not be loaded.')} <button type="button" className="pp-link" onClick={() => void clients.refetch()}>{t('Try again')}</button></p>}
      {!value && warning && <span className="offer-flag is-warning">{t(shortText(warning))}</span>}
    </div>
  );
}

/** Shown to everybody who edits, changed by a Manager only. A suggestion is only taken over by a click. */
function AccountManagerField({ offer, form, mark, onChange, children }: { offer: Offer; form: Form; mark: Mark; onChange: (id: string) => void; children: ReactNode }) {
  const { t } = usePrefs();
  const options = usePreProjectOptions().data?.account_managers ?? [];
  const { account_manager: am, suggested_account_manager: idea, can_assign_account_manager: canAssign, client_organisation: client } = offer.assignment ?? {};
  // The suggestion is about the saved client.
  const suggested = idea && !form.account_manager_id && form.client_organisation_id === (client?.id ?? '') ? idea : null;
  const list: Person[] = am && !options.some((p) => p.id === am.id) ? [am, ...options] : options;
  return (
    <div id="offer-account_manager_id" tabIndex={-1}>
      {canAssign ? (
        <label>{t('Account Manager')}
          <select className="input" value={form.account_manager_id} {...mark} onChange={(e) => onChange(e.target.value)}>
            <option value="">{t('Not assigned')}</option>
            {list.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
      ) : <p className="offer-fixed"><span>{t('Account Manager')}</span>{am?.name ?? t('Not assigned')} <small>{t('Only a Manager can change this.')}</small></p>}
      {children}
      {suggested && <p className="pp-muted">{t('Suggested: {name}, the client’s Account Manager.', { name: suggested.name })} {canAssign && <button type="button" className="pp-link" onClick={() => onChange(suggested.id)}>{t('Select {name}', { name: suggested.name })}</button>}</p>}
    </div>
  );
}
