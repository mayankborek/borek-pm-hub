import { ApiError, describeApiError } from '@/shared/api/client';
import { translate as t } from '@/shared/prefs/translate';

/** Same limit as the backend (MAX_PROMPT_CHARS). */
export const MAX_PROMPT = 2000;

const TEXT: Record<string, string> = {
  AI_NOT_CONFIGURED: 'AI reports are not available at the moment.',
  AI_UNAVAILABLE: 'The AI service can not be reached right now. Please try again later.',
  AI_OVERLOADED: 'The AI service has too many requests right now. Please try again in a few minutes.',
  AI_BUSY: 'Several reports are being written right now. Please try again shortly.',
  AI_TIMEOUT: 'Writing the report took too long. Please try again, or choose a shorter period.',
  AI_INVALID_RESPONSE: 'The AI did not return a usable report. Please try again or change the prompt.',
  AI_REPORT_IN_PROGRESS: 'Your last report is still being written. Please wait until it is done.',
  AI_REPORT_INTERNAL: 'This report was written from internal project information and can not be shared with the client.',
  REPORT_DATA_INSUFFICIENT: 'There is not enough project information for this period. Please choose another period.',
  VALIDATION_ERROR: 'Please check the report name, the period and the prompt.',
  NO_CLIENT_PORTAL: 'This project has no client. Please choose an internal report.',
  PROJECT_ARCHIVED: 'This project is archived. Reports can no longer be created.',
  PROJECT_CANCELLED: 'This project is cancelled. Reports can no longer be created.',
  VERSION_CONFLICT: 'This report was changed in the meantime. Please check the latest version and try again.',
};

/** Why an AI report could not be written (or shared), in the reader's language. Never the provider's own words. */
export function describeAiError(err: unknown, fallback: string): string {
  if (!(err instanceof ApiError)) {
    return t('The connection was interrupted. Please check the report list before you try again: the report may already be there.');
  }
  const code = (err.body as { error?: { code?: string } } | undefined)?.error?.code;
  if (code && TEXT[code]) return t(TEXT[code]);
  if (code === 'RATE_LIMITED') {
    const minutes = Math.max(1, Math.ceil((err.retryAfter ?? 60) / 60));
    return t(minutes === 1 ? 'You have reached the limit for AI reports. Please try again in 1 minute.' : 'You have reached the limit for AI reports. Please try again in {n} minutes.', { n: minutes });
  }
  if (err.status === 403 || err.status === 404) return t('You do not have access to this project or report.');
  if (err.status === 504) return t(TEXT.AI_TIMEOUT); // the web server gave up before the API answered
  if (err.status === 502 || err.status === 503) return t(TEXT.AI_UNAVAILABLE);
  return describeApiError(err, fallback);
}
