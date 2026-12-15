const parse = (iso: string) => new Date(`${iso}T00:00:00Z`);
/** A date the API has not set (null) shows as an en dash. */
const fmt = (lang: string, iso: string | null | undefined, o: Intl.DateTimeFormatOptions) =>
  iso ? parse(iso).toLocaleDateString(lang === 'de' ? 'de-DE' : 'en-GB', { timeZone: 'UTC', ...o }) : '–';

/** 06 Nov */
export const dayMonth = (lang: string, iso: string | null) => fmt(lang, iso, { day: '2-digit', month: 'short' }).replace('.', '');
/** 6 Nov 2026 */
export const longDate = (lang: string, iso: string | null) => fmt(lang, iso, { day: 'numeric', month: 'short', year: 'numeric' });
/** 2 Nov */
export const shortDate = (lang: string, iso: string) => fmt(lang, iso, { day: 'numeric', month: 'short' });
/** 02 Nov 2026 */
export const paddedDate = (lang: string, iso: string | null) => fmt(lang, iso, { day: '2-digit', month: 'short', year: 'numeric' });

/** The calendar day of a timestamp where the person is (YYYY-MM-DD), for the date helpers above. */
export function localDay(stamp: string) {
  const d = new Date(stamp);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
/** 14:05, in the person's own time zone (timestamps from the API are UTC). */
export const localTime = (lang: string, stamp: string) =>
  new Date(stamp).toLocaleTimeString(lang === 'de' ? 'de-DE' : 'en-GB', { hour: '2-digit', minute: '2-digit' });

/** 24–30 Oct 2026 (or 28 Oct – 3 Nov 2026 across months). */
export function dateRange(lang: string, start: string, end: string) {
  const s = parse(start);
  const e = parse(end);
  if (s.getUTCMonth() === e.getUTCMonth() && s.getUTCFullYear() === e.getUTCFullYear()) {
    const day = s.getUTCDate();
    return `${day}–${longDate(lang, end)}`;
  }
  return `${shortDate(lang, start)} – ${longDate(lang, end)}`;
}

/** A published percentage, or an en dash when none was published (never a made-up 0%). */
export const pct = (n: number | null) => (n === null ? '–' : `${n}%`);

export const initialsOf = (name: string) =>
  name
    .split(' ')
    .map((p) => p.charAt(0))
    .join('')
    .slice(0, 2)
    .toUpperCase();
