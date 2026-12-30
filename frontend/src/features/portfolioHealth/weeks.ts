const DAY = 86_400_000;

/** Calendar days as ISO strings (UTC math, so daylight saving never shifts a date). */
export const dayNumber = (iso: string) => Date.parse(`${iso}T00:00:00Z`) / DAY;
export const isoOf = (n: number) => new Date(n * DAY).toISOString().slice(0, 10);
export const addDays = (iso: string, n: number) => isoOf(dayNumber(iso) + n);

/** The Monday of the week an ISO date falls in. */
export const mondayOf = (iso: string) => addDays(iso, -((new Date(`${iso}T00:00:00Z`).getUTCDay() + 6) % 7));

export const localToday = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};

/** The first day of the month `n` months after the month an ISO date falls in. */
const monthStart = (iso: string, n = 0) => new Date(Date.UTC(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1 + n, 1)).toISOString().slice(0, 10);
const quarterStart = (iso: string) => monthStart(iso, -((Number(iso.slice(5, 7)) - 1) % 3));

/** A choice of months: its first day and how many, "2026-12-01/3". */
const period = (start: string, months: number) => `${start}/${months}`;

/** What the roadmap opens on: three months, close enough to tell milestones a few days apart. In the first half of a month the last one is still in view. */
export const defaultPeriod = (today: string) => period(monthStart(addDays(today, -15)), 3);

/** The choices of months: the three around today, then nine-month spans from a year back to half a year ahead, oldest first. */
export const periodOptions = (today: string): string[] => {
  const quarter = quarterStart(addDays(today, -45));
  return [defaultPeriod(today), ...Array.from({ length: 7 }, (_, i) => period(monthStart(quarter, (i - 4) * 3), 9))];
};

/** The dates a roadmap shows, both included. */
export interface Dates {
  from: string;
  to: string;
}

export const periodWindow = (choice: string): Dates => {
  const [from, months] = choice.split('/');
  return { from, to: addDays(monthStart(from, Number(months)), -1) };
};

/** Monday to Sunday, `n` weeks from the week of `today`. */
export const weekWindow = (today: string, n = 0): Dates => {
  const from = addDays(mondayOf(today), n * 7);
  return { from, to: addDays(from, 6) };
};

/** The server shows at most 24 months. */
const MAX_DAYS = 730;
const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
/** A usable pair of dates, or null. */
export const parseDates = (from: string | null, to: string | null): Dates | null => {
  if (!from || !ISO_DAY.test(from) || Number.isNaN(dayNumber(from))) return null;
  const last = to ?? addDays(from, 6);
  if (!ISO_DAY.test(last) || Number.isNaN(dayNumber(last))) return null;
  const days = dayNumber(last) - dayNumber(from);
  return days >= 0 && days <= MAX_DAYS ? { from, to: last } : null;
};

export type TickUnit = 'day' | 'week' | 'month';

/** The lines on the time axis: every day up to two weeks, every Monday up to ten weeks, else the first of each month. */
export function ticksOf({ from, to }: Dates): { unit: TickUnit; ticks: string[] } {
  const days = dayNumber(to) - dayNumber(from) + 1;
  const unit: TickUnit = days <= 14 ? 'day' : days <= 70 ? 'week' : 'month';
  const ticks: string[] = [];
  let day = from;
  if (unit === 'week' && mondayOf(from) !== from) day = addDays(mondayOf(from), 7);
  if (unit === 'month' && monthStart(from) !== from) day = monthStart(from, 1);
  for (; day <= to; day = unit === 'month' ? monthStart(day, 1) : addDays(day, unit === 'week' ? 7 : 1)) ticks.push(day);
  return { unit, ticks };
}

/** "Aug 2": month and day for the weekly labels. */
export const monthDay = (iso: string, lang: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString(lang, { month: 'short', day: 'numeric', timeZone: 'UTC' });
