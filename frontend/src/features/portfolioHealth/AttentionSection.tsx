import { useState } from 'react';
import { parseApiError } from '@/features/projects/projectsApi';
import type { ProjectRef } from './portfolioHealthApi';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Pill, type Tone } from '@/shared/ui/Pill';
import { useToast } from '@/shared/ui/Toast';
import {
  MAX_ATTENTION_TEXT,
  useAddAttention,
  useAttentionItems,
  useResolveAttention,
  useUpdateAttention,
  type AttentionItem,
  type AttentionState,
  type AttentionType,
} from './attentionApi';
import { Fold } from './Fold';
import { EditDialog } from './PortfolioHealthPage';
import { ProjectName } from './ProjectName';

const TYPE: Record<AttentionType, string> = { decision: 'Decision', nudge: 'Nudge', client_answer: 'Client answer' };
const STATE: Record<AttentionState, { label: string; tone: Tone }> = {
  open: { label: 'Open', tone: 'risk' },
  communicated: { label: 'Communicated', tone: 'progress' },
  resolved: { label: 'Resolved', tone: 'neutral' },
};

type Editing = { item: AttentionItem } | 'new' | null;

/** Attention items for management, one card per project. */
export function AttentionSection({ projects, open }: { projects: ProjectRef[]; open: number }) {
  const { t } = usePrefs();
  if (projects.length === 0) return null;
  return (
    <Fold title={t('Attention items')} count={t('{n} open', { n: open })}>
      <p className="ph-card-sub">{t('Decisions, nudges and client answers management needs to act on (up to 5 open per project).')}</p>
      <div className="ph-atts">
        {projects.map((p) => (
          <AttentionCard key={p.id} project={p} />
        ))}
      </div>
    </Fold>
  );
}

/** Management attention items of one project. The lead PM adds, edits and resolves (max 5 open); everyone else reads. */
export function AttentionCard({ project }: { project: ProjectRef }) {
  const { t } = usePrefs();
  const toast = useToast();
  const { data, isError } = useAttentionItems(project.id);
  const resolve = useResolveAttention(project.id);
  const [editing, setEditing] = useState<Editing>(null);

  const onResolve = (item: AttentionItem) =>
    resolve.mutate(item, {
      onSuccess: () => toast.success(t('Item resolved')),
      onError: (err) => toast.error(parseApiError(err).message),
    });

  const full = !!data && data.open_count >= data.limit;
  return (
    <section className="ph-att ph-panel" aria-label={project.name}>
      <header>
        <strong className="ph-name">
          <ProjectName id={project.id} name={project.name} />
          {data ? ` · ${data.open_count}/${data.limit}` : ''}
        </strong>
        {data?.can_edit && (
          <button type="button" className="ph-edit" disabled={full} title={full ? t('Open items are limited to {max}', { max: data.limit }) : undefined} onClick={() => setEditing('new')}>
            {t('+ Add item')}
          </button>
        )}
      </header>

      {isError ? (
        <p className="ph-sub">{t('Could not load attention items.')}</p>
      ) : !data ? (
        <p className="ph-sub">{t('Loading…')}</p>
      ) : data.items.length === 0 ? (
        <p className="ph-sub">{t('No attention items.')}</p>
      ) : (
        <ul>
          {data.items.map((item) => (
            <li key={item.id} className={item.state === 'resolved' ? 'ph-att-done' : undefined}>
              <div className="ph-att-tags">
                <Pill tone="neutral">{TYPE[item.type]}</Pill>
                <Pill tone={STATE[item.state].tone}>{STATE[item.state].label}</Pill>
              </div>
              <p className="ph-note">{item.text}</p>
              {data.can_edit && item.state !== 'resolved' && (
                <div className="ph-att-actions">
                  <button type="button" className="ph-edit" onClick={() => setEditing({ item })}>{t('Edit')}</button>
                  <button type="button" className="ph-edit" disabled={resolve.isPending} onClick={() => onResolve(item)}>{t('Resolve')}</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      {editing && <AttentionDialog projectId={project.id} item={editing === 'new' ? null : editing.item} onClose={() => setEditing(null)} />}
    </section>
  );
}

function AttentionDialog({ projectId, item, onClose }: { projectId: string; item: AttentionItem | null; onClose: () => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const add = useAddAttention(projectId);
  const update = useUpdateAttention(projectId);
  const [text, setText] = useState(item?.text ?? '');
  const [type, setType] = useState<AttentionType>(item?.type ?? 'decision');
  const [state, setState] = useState<'open' | 'communicated'>(item?.state === 'communicated' ? 'communicated' : 'open');
  const [error, setError] = useState('');

  const submit = () => {
    const clean = text.trim();
    if (!clean) return setError(t('Text cannot be empty.'));
    const done = {
      onSuccess: () => {
        toast.success(t('Attention item saved'));
        onClose();
      },
      onError: (err: unknown) => setError(parseApiError(err).message),
    };
    if (item) update.mutate({ item, input: { text: clean, type, state } }, done);
    else add.mutate({ text: clean, type, state }, done);
  };

  return (
    <EditDialog title={item ? 'Edit attention item' : 'Add attention item'} error={error} busy={add.isPending || update.isPending} onSubmit={submit} onClose={onClose}>
      <div className="field">
        <label htmlFor="ph-att-type">{t('Type')}</label>
        <select id="ph-att-type" className="input" value={type} onChange={(e) => setType(e.target.value as AttentionType)}>
          {(Object.keys(TYPE) as AttentionType[]).map((k) => (
            <option key={k} value={k}>{t(TYPE[k])}</option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="ph-att-state">{t('State')}</label>
        <select id="ph-att-state" className="input" value={state} onChange={(e) => setState(e.target.value as 'open' | 'communicated')}>
          <option value="open">{t('Open')}</option>
          <option value="communicated">{t('Communicated')}</option>
        </select>
      </div>
      <div className="field">
        <label htmlFor="ph-att-text">{t('Text')}</label>
        <textarea id="ph-att-text" className="input" rows={4} maxLength={MAX_ATTENTION_TEXT} value={text} onChange={(e) => setText(e.target.value)} />
        <small className="ph-sub">{text.length}/{MAX_ATTENTION_TEXT}</small>
      </div>
    </EditDialog>
  );
}
