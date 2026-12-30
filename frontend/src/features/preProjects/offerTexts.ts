import { ApiError } from '@/shared/api/client';
import { translate } from '@/shared/prefs/translate';
import type { OfferIssue } from './preProjectsApi';

/** What the server found, in a few words next to the value it is about. */
const SHORT: Record<string, string> = {
  before_start: 'End is before the start', duplicate: 'Name used twice', unknown_phase: 'Phase not in the list', too_long: 'Too long', string_too_long: 'Too long', outside_project: 'Outside the project period',
  unknown_client: 'Not active any more', client_exists: 'Client exists already', client_archived: 'Client is archived', client_differs: 'Different in the offer', wrong_role: 'Not active any more',
  no_account_manager: 'Not assigned', inactive_account_manager: 'Not active any more', not_their_client: 'Not assigned to this client',
};
const MISSING: Record<string, string> = { project_name: 'Project name missing', client: 'Client missing', start_date: 'Start date missing', end_date: 'End date missing', due_date: 'Due date missing' };
export const shortText = (i: Pick<OfferIssue, 'field' | 'issue'>) => (i.issue === 'missing' ? MISSING[i.field.split('.').at(-1)!] : SHORT[i.issue]) ?? 'Check this';

/** The sentences of CR 1 for what saving an edit needs. */
const REQUIRED: Record<string, string> = {
  project_name: 'Add a project name.',
  phases: 'Every phase needs a start and an end date, and the end can’t be before the start.',
  milestones: 'Every milestone needs a due date.',
};
/** Next to a field of the edit form: the sentence of CR 1 where it has one. */
export const fieldText = (i: Pick<OfferIssue, 'field' | 'issue'>) => ((i.issue === 'missing' || i.issue === 'before_start') && REQUIRED[i.field.split('.')[0]]) || shortText(i);

const errorOf = (err: unknown) => (err instanceof ApiError ? (err.body as { error?: { code?: string; details?: OfferIssue[] } } | undefined)?.error : undefined);
export const codeOf = (err: unknown) => errorOf(err)?.code;
export const detailsOf = (err: unknown): OfferIssue[] => {
  const details = errorOf(err)?.details;
  return Array.isArray(details) ? details.filter((d) => typeof d?.field === 'string') : [];
};

/** Why saving or sending failed, in the user's words. What the server wrote is never shown. */
export function offerProblem(err: unknown, texts: Record<string, string>, fallback: string): string {
  if (!(err instanceof ApiError)) return translate('No connection to the server. Check your connection and try again.');
  const known = texts[codeOf(err) ?? ''];
  if (known) return translate(known);
  if (err.status === 401) return translate('Your session has ended. Sign in again.');
  if (err.status === 403 || err.status === 404) return translate('You can’t change this offer any more.');
  if (err.status === 429) return translate('Too many requests. Try again shortly.');
  return translate(fallback);
}
