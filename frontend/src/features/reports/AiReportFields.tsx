import { useId } from 'react';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { MAX_PROMPT } from './aiReport';
import type { PeriodKind } from './reportsStaffApi';

const PERIOD_LABEL: Record<PeriodKind, string> = { overall: 'Whole project', weekly: 'Weekly', custom: 'Custom dates' };
export const AI_PERIODS: PeriodKind[] = ['overall', 'weekly', 'custom'];

export interface Period {
  period_kind: PeriodKind;
  start: string;
  end: string;
}

export const periodValid = (p: Period) => p.period_kind === 'overall' || !!(p.start && (p.period_kind === 'weekly' || (p.end && p.end >= p.start)));

/** The period as the API takes it. */
export const periodSettings = (p: Period) => ({
  period_kind: p.period_kind,
  period_start: p.period_kind === 'overall' ? null : p.start,
  period_end: p.period_kind === 'custom' ? p.end : null,
});

/** Reporting period of the Generate report dialogs: a choice when there is more than one, and its dates. */
export function PeriodFields({ value, periods, onChange }: { value: Period; periods: PeriodKind[]; onChange: (p: Partial<Period>) => void }) {
  const { t } = usePrefs();
  return (
    <div className="rep-stack">
      {periods.length > 1 && (
        <label>{t('Period')}
          <select value={value.period_kind} onChange={(e) => onChange({ period_kind: e.target.value as PeriodKind })}>
            {periods.map((p) => <option key={p} value={p}>{t(PERIOD_LABEL[p])}</option>)}
          </select>
        </label>
      )}
      {value.period_kind !== 'overall' && (
        <div className="rep-pair">
          <label>{t(value.period_kind === 'weekly' ? 'Any day of the week' : 'Start')}
            <input type="date" required value={value.start} onChange={(e) => onChange({ start: e.target.value })} />
          </label>
          {value.period_kind === 'custom' && (
            <label>{t('End')}<input type="date" required min={value.start} value={value.end} onChange={(e) => onChange({ end: e.target.value })} /></label>
          )}
        </div>
      )}
    </div>
  );
}

/** What the AI should write about. */
export function PromptField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { t, lang } = usePrefs();
  const id = useId();
  return (
    <div className="rep-prompt">
      <label htmlFor={id}>{t('Prompt')}</label>
      <p id={`${id}-hint`}>{t('Describe what the report should cover. The AI writes it from the project information you are allowed to see.')}</p>
      <textarea
        id={id}
        rows={5}
        required
        maxLength={MAX_PROMPT}
        value={value}
        aria-describedby={`${id}-hint ${id}-foot`}
        onChange={(e) => onChange(e.target.value)}
        placeholder={t('Example: Summarise the progress for the steering committee. Focus on reached milestones, open change requests and the next steps.')}
      />
      <div id={`${id}-foot`} className="rep-promptf">
        {/* The app's language; the German text says German. */}
        <span>{t('The report is written in English.')}</span>
        <span>{t('{n} of {max} characters', { n: value.length.toLocaleString(lang), max: MAX_PROMPT.toLocaleString(lang) })}</span>
      </div>
    </div>
  );
}

/** Below the fields: that the report is being written, or why it could not be. Announced by screen readers. */
export function AiStatus({ pending, error }: { pending: boolean; error: string | null }) {
  const { t } = usePrefs();
  return (
    <>
      <div role="status">
        {pending && <p className="rep-aibox"><i className="rep-spin" aria-hidden="true" />{t('The AI is writing your report. This can take up to a minute. Please keep this window open.')}</p>}
      </div>
      <div role="alert">
        {error && !pending && <p className="rep-aibox rep-aierr"><span>{error} {t('Your entries are still here.')}</span></p>}
      </div>
    </>
  );
}
