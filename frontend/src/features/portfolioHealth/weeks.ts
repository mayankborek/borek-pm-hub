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

/** The roadmap shows this many weeks before the chosen week and after it. */
export const WEEKS_BEFORE = 17;
export const WEEKS_AFTER = 4;

/** Mondays offered in the Week dropdown: the last 12 weeks up to 4 ahead, newest first. */
export const weekOptions = (today: string): string[] => {
  const monday = mondayOf(today);
  return Array.from({ length: 17 }, (_, i) => addDays(monday, (4 - i) * 7));
};

/** The roadmap window for a chosen Monday, and its weekly tick dates (every 7 days). */
export function roadmapWindow(monday: string) {
  const from = addDays(monday, -WEEKS_BEFORE * 7);
  const to = addDays(monday, WEEKS_AFTER * 7 + 6);
  const ticks = Array.from({ length: WEEKS_BEFORE + WEEKS_AFTER + 1 }, (_, i) => addDays(from, i * 7));
  return { from, to, ticks };
}

/** "Aug 2": month and day for the weekly labels. */
export const monthDay = (iso: string, lang: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString(lang, { month: 'short', day: 'numeric', timeZone: 'UTC' });
