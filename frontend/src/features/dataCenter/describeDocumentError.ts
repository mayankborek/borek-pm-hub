import { ApiError, describeApiError } from '@/shared/api/client';
import { translate as t } from '@/shared/prefs/translate';

const TEXTS: Record<string, string> = {
  UNSUPPORTED_FILE_TYPE: 'This file type is not allowed.',
  FILE_TOO_LARGE: 'The file is larger than 25 MB.',
  PAYLOAD_TOO_LARGE: 'The file is larger than 25 MB.',
  FILE_MISSING: 'This document is no longer available.',
  NOT_FOUND: 'This document is no longer available.',
  FORBIDDEN: 'You no longer have access to these documents.',
};

/** The usual refusals in the user's language; anything else as the rest of the app shows it. */
export function describeDocumentError(err: unknown, fallback: string): string {
  if (!(err instanceof ApiError)) return t('No connection to the server.');
  const error = (err.body as { error?: { code?: string; details?: { issue?: string; message?: string }[] } } | undefined)?.error;
  // A message with several files: which of them was refused.
  const file = error?.details?.find((d) => d.issue === 'refused_file')?.message;
  const text = error?.code && TEXTS[error.code] ? t(TEXTS[error.code]) : describeApiError(err, t(fallback));
  return file ? `${file}: ${text}` : text;
}
