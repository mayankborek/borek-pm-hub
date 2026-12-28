import { useRef, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { AI_PERIODS, AiStatus, PeriodFields, periodSettings, periodValid, PromptField, type Period } from '@/features/reports/AiReportFields';
import { describeAiError } from '@/features/reports/aiReport';
import { usePortalPaths } from './portalPaths';
import { useGenerateClientReport } from './reportsApi';

/**
 * Generate report for clients: the type Other, written by the AI from what the portal shows them. The server decides
 * what that is. The other report types, editing and sharing for clients belong to Final Changes 5.
 */
export function ClientAiReportDialog({ projectId, projectName, today, onClose }: { projectId: string; projectName: string; today: string; onClose: () => void }) {
  const pp = usePortalPaths();
  const { t, lang } = usePrefs();
  const navigate = useNavigate();
  const generate = useGenerateClientReport(projectId);
  const [title, setTitle] = useState('');
  const [prompt, setPrompt] = useState('');
  const [period, setPeriod] = useState<Period>({ period_kind: 'overall', start: `${today.slice(0, 8)}01`, end: today });
  const [error, setError] = useState<string | null>(null);
  const sending = useRef(false); // a second submit before React has disabled the button
  const pending = generate.isPending;
  const valid = title.trim() && prompt.trim() && periodValid(period);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (sending.current || !valid) return;
    sending.current = true;
    setError(null);
    generate.mutate(
      { kind: 'other', title: title.trim(), prompt: prompt.trim(), language: lang, ...periodSettings(period) },
      {
        onSuccess: (r) => navigate(pp.report(projectId, r.id)),
        onError: (err) => setError(describeAiError(err, t('The report could not be created.'))),
        onSettled: () => { sending.current = false; },
      },
    );
  };

  return (
    <div className="rep-modal-bg" onClick={(e) => e.target === e.currentTarget && !pending && !prompt.trim() && onClose()}>
      <form className="rep-modal" role="dialog" aria-modal="true" aria-label={t('Generate report')} aria-busy={pending} onSubmit={submit} onKeyDown={(e) => e.key === 'Escape' && !pending && !prompt.trim() && onClose()}>
        <button type="button" className="rep-x" disabled={pending} onClick={onClose} aria-label={t('Close')}>×</button>
        <h2>{t('Generate report')}</h2>
        <p>{t('The AI only uses information that is shared with you in this portal. The report is a draft that only you can see.')}</p>
        <div className="rep-projbox"><span>{t('Project')}</span><b>{projectName}</b></div>
        <fieldset className="rep-body" disabled={pending}>
          <label>{t('Report name')}
            <input autoFocus required value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <PeriodFields value={period} periods={AI_PERIODS} onChange={(p) => setPeriod((x) => ({ ...x, ...p }))} />
          <PromptField value={prompt} onChange={setPrompt} />
        </fieldset>
        <AiStatus pending={pending} error={error} />
        <div className="rep-mact">
          <button type="button" className="rep-link" disabled={pending} onClick={onClose}>{t('Cancel')}</button>
          <button type="submit" className="btn primary" disabled={pending || !valid}>{t(pending ? 'Generating…' : 'Generate report')}</button>
        </div>
      </form>
    </div>
  );
}
