import { useId, useRef, useState, type FormEvent } from 'react';
import { ApiError, describeApiError } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useCreateReport, useTeamReportOptions, type ReportKind, type StaffReport } from './reportsStaffApi';
import './borekReport.css';

type MainKind = Extract<ReportKind, 'project_status' | 'milestones' | 'steering' | 'ai'>;
const CHOICES: [MainKind, string, string][] = [
  ['project_status', 'Status report', 'Health, milestones, open decisions and change requests'],
  ['milestones', 'Milestone report', 'Every milestone with its acceptance criterion, and the phase plan'],
  ['steering', 'Steering summary', 'One page for management: verdict, decisions and what comes next'],
  ['ai', 'AI report', 'Describe what you need and AI writes it from the project data'],
];
const EXAMPLES = ['Update for the client’s management', 'Risks and what we do about them', 'What we need from the client this month'];
const MAX_REQUEST = 4000; // the server's limit

const AI_PROBLEM: Record<string, string> = {
  AI_LIMIT: 'You have reached the number of AI reports for today. Try tomorrow.',
  AI_DECLINED: 'This report could not be written. Describe it in other words.',
  AI_REPORT_IN_PROGRESS: 'Your last report is still being written. Please wait until it is done.',
  PROJECT_ARCHIVED: 'This project is archived. Reports can no longer be created.',
  PROJECT_CANCELLED: 'This project is cancelled. Reports can no longer be created.',
};
const TOO_MANY = ['AI_TOO_MANY_REQUESTS', 'RATE_LIMITED', 'AI_BUSY', 'AI_OVERLOADED'];

/** Why AI could not write the report. Never the provider's own words. */
export function aiReportProblem(err: unknown): string {
  const code = err instanceof ApiError ? (err.body as { error?: { code?: string } } | undefined)?.error?.code : undefined;
  if (code && TOO_MANY.includes(code)) return 'Too many requests. Try again in a minute.';
  return (code && AI_PROBLEM[code]) || 'AI could not write the report. Try again.';
}

/** The Reports tab's "Generate a report": four types, one button. The report opens as soon as it is there. */
export function GenerateReportCard({ projectId, external, onCreated, onMore }: { projectId: string; external: boolean; onCreated: (r: StaffReport) => void; onMore: () => void }) {
  const { t, lang } = usePrefs();
  const id = useId();
  const options = useTeamReportOptions(projectId).data;
  const create = useCreateReport(projectId, 'team');
  const [kind, setKind] = useState<MainKind>('project_status');
  const [request, setRequest] = useState('');
  const [clientData, setClientData] = useState(false);
  const [problem, setProblem] = useState('');
  const field = useRef<HTMLTextAreaElement>(null);
  const noAi = options?.ai_report === false;
  const ai = kind === 'ai';

  if (options && !options.can_generate) {
    return (
      <section className="gen" aria-labelledby={`${id}-title`}>
        <h3 id={`${id}-title`}>{t('Generate a report')}</h3>
        <p className="gen-hint">{t('You can read the reports of this project. Only its Project Manager can create new ones.')}</p>
      </section>
    );
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (create.isPending) return;
    if (ai && !request.trim()) {
      setProblem(t('Describe what the report should show.'));
      field.current?.focus();
      return;
    }
    setProblem('');
    create.mutate(
      { kind, period_kind: 'overall', language: lang, ...(ai && { prompt: request.trim(), client_data: external && clientData }) },
      { onSuccess: onCreated, onError: (err) => setProblem(ai ? t(aiReportProblem(err)) : describeApiError(err, t('The report could not be created.'))) },
    );
  };

  return (
    <form className="gen" aria-labelledby={`${id}-title`} onSubmit={submit} noValidate>
      <h3 id={`${id}-title`}>{t('Generate a report')}</h3>
      <p className="gen-hint">{t('Every report uses the Borek layout: cover, contents, chapters and a closing page. Nothing to format.')}</p>
      <fieldset disabled={create.isPending}>
        <legend className="bp-text">{t('Report type')}</legend>
        <div className="gen-tiles">
          {CHOICES.map(([k, name, text]) => {
            const off = k === 'ai' && noAi;
            return (
              <label key={k} className={off ? 'gen-tile gen-off' : 'gen-tile'}>
                <input type="radio" name={`${id}-kind`} checked={kind === k} disabled={off} onChange={() => { setKind(k); setProblem(''); }} />
                <b>{t(name)}</b>
                <small>{t(off ? 'AI is not available. It is not set up yet; the other reports work.' : text)}</small>
              </label>
            );
          })}
        </div>
        {ai && (
          <div className="gen-ai">
            <label htmlFor={`${id}-ask`}>{t('What should the report show?')}</label>
            <textarea
              ref={field}
              id={`${id}-ask`}
              rows={4}
              maxLength={MAX_REQUEST}
              value={request}
              aria-invalid={!!problem && !request.trim()}
              aria-describedby={`${id}-problem`}
              onChange={(e) => { setRequest(e.target.value); setProblem(''); }}
              placeholder={t('E.g. a one-page update for the client’s management: what was done, what comes next, what we need from them.')}
            />
            <div className="gen-examples" role="group" aria-label={t('Examples')}>
              {EXAMPLES.map((x) => <button key={x} type="button" onClick={() => { setRequest(t(x)); setProblem(''); field.current?.focus(); }}>{t(x)}</button>)}
            </div>
            {external && (
              <label className="gen-check">
                <input type="checkbox" checked={clientData} onChange={(e) => setClientData(e.target.checked)} />
                <span>{t('Use only data the client may see')}<small>{t('Without this, the report can contain internal information and cannot be shared with the client.')}</small></span>
              </label>
            )}
          </div>
        )}
      </fieldset>
      <div id={`${id}-problem`} role="alert">{problem && <p className="gen-problem">{problem}</p>}</div>
      <button type="submit" className="btn gen-go" disabled={create.isPending}>{t('Generate report')}</button>
      <div role="status">{create.isPending && <p className="gen-wait"><i className="rep-spin" aria-hidden="true" />{t(ai ? 'Writing the report…' : 'Generating…')}</p>}</div>
      <button type="button" className="gen-more" disabled={create.isPending} onClick={onMore}>{t('More reports: tasks, change requests, a week or period, your own text')}</button>
    </form>
  );
}
