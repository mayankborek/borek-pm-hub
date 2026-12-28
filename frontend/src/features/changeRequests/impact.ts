import type { ImpactUnit } from './changeRequestsStaffApi';

type T = (text: string, vars?: Record<string, string | number>) => string;

const ONE: Record<ImpactUnit, string> = { hours: '{n} hour', days: '{n} day', weeks: '{n} week' };

export const amount = (t: T, value: number, unit: ImpactUnit | null) =>
  t(Math.abs(value) === 1 ? ONE[unit ?? 'days'] : `{n} ${unit ?? 'days'}`, { n: value });

/** "+14 days", "-2 days" or "No schedule impact", the same on the staff and the client side. */
export const scheduleText = (t: T, value: number, unit: ImpactUnit | null) =>
  value === 0 ? t('No schedule impact') : `${value > 0 ? '+' : ''}${amount(t, value, unit)}`;
