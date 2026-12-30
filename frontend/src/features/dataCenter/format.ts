import type { DataCenterRole } from './dataCenterApi';

export const ROLE: Record<DataCenterRole, string> = { client: 'Client', pm: 'Project Manager', account_manager: 'Account Manager', manager: 'Manager' };

export const size = (bytes: number) => (bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`);

export function when(iso: string) {
  const date = new Date(iso);
  return date.toLocaleString(document.documentElement.lang === 'de' ? 'de-DE' : 'en-GB', {
    day: 'numeric',
    month: 'short',
    year: date.getFullYear() === new Date().getFullYear() ? undefined : 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

/** The backend's limit per file (MAX_UPLOAD_MB). The backend decides; checking here only saves sending a large file for nothing. */
export const MAX_UPLOAD_MB = 25;
const MAX_BYTES = MAX_UPLOAD_MB * 1024 * 1024;

/** Why a chosen file can not be sent, or undefined. */
export function refuseFile(file: File): string | undefined {
  if (file.size === 0) return 'The file is empty.';
  if (file.size > MAX_BYTES) return 'The file is larger than 25 MB.';
  return undefined;
}
