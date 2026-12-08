import type { ClientHealth, MilestoneState } from '@/features/client/types';

/** Badge class from the design: green by default, red for late or off track, grey outline for planned. */
export const healthBadge = (h: ClientHealth | null) => (h === 'on_track' ? 'badge' : 'badge late');

export const milestoneBadge = (s: MilestoneState) =>
  s === 'done' ? 'badge' : s === 'late' || s === 'at_risk' ? 'badge late' : 'badge plan';

/** 2 Nov 2026, in the user's language. */
export const dateText = (lang: string, iso: string | null) => {
  if (!iso) return '—';
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(lang === 'de' ? 'de-DE' : 'en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
};
