import { ApiError, describeApiError } from '@/shared/api/client';
import { translate as t } from '@/shared/prefs/translate';

interface Detail {
  field: string;
  issue: string;
}
interface ErrorBody {
  error?: { code?: string; details?: Detail[] };
}

const TEXT: Record<string, string> = {
  VERSION_CONFLICT: 'This request was changed in the meantime. Please check the latest version and try again.',
  WAITING_FOR_CLIENT: 'The assessment was already sent to the client and can no longer be changed.',
  CHANGE_REQUEST_CLOSED: 'This request has already been decided.',
  NOT_WAITING_FOR_CLIENT: 'This request is not waiting for your approval.',
  NOT_PENDING: 'The review of this request has already started.',
  REVIEW_NOT_STARTED: 'Start the review first.',
  CLIENT_DECIDES: 'On a client project the client approves or declines.',
  MILESTONE_CHANGED:
    'The milestone changed after this assessment was sent, so it can no longer be approved. Please contact your Account Manager. You can still decline it.',
  FORBIDDEN: 'You do not have permission to do this.',
};

const FIELD_TEXT: Record<string, string> = {
  needs_new_date: 'Choose the new date, or clear the milestone.',
  date_without_impact: 'The new date is the same as the current one. Clear it or choose another date.',
  milestone_not_open: 'This milestone is reached or not visible to the client. Choose another one or clear it.',
  unknown_milestone: 'Choose a milestone of this project.',
};
const REQUIRED: Record<string, string> = {
  impact_schedule_value: 'Enter the schedule impact (0 = no impact).',
  impact_effort_value: 'Enter the effort (0 = no effort).',
  impact_scope: 'Describe what the change means for the client.',
};

const bodyOf = (err: unknown) => (err instanceof ApiError ? (err.body as ErrorBody | undefined)?.error : undefined);

export const crErrorCode = (err: unknown) => bodyOf(err)?.code;

/** What went wrong with a change request, in the reader's language. */
export function describeCrError(err: unknown, fallback: string): string {
  const body = bodyOf(err);
  if (body?.code === 'VALIDATION_ERROR' && body.details?.length) return t('The assessment is not complete. Please check the marked fields.');
  const known = body?.code && TEXT[body.code];
  return known ? t(known) : describeApiError(err, fallback);
}

export const requiredText = (field: string) => REQUIRED[field] ?? 'Please check this value.';

/** Field name -> what to correct (English key), from the server's answer. */
export function crFieldErrors(err: unknown): Record<string, string> {
  const body = bodyOf(err);
  if (body?.code !== 'VALIDATION_ERROR') return {};
  return Object.fromEntries(
    (body.details ?? []).map((d) => [d.field.replace(/_unit$/, '_value'), d.issue === 'required' ? requiredText(d.field) : (FIELD_TEXT[d.issue] ?? 'Please check this value.')]),
  );
}
