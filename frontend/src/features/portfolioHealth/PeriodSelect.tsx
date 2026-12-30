import { useState } from 'react';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { parseDates, type Dates } from './weeks';

/** The dates the roadmap shows: a week, own dates, or months. `dates` is null while months are shown. */
export function PeriodSelect({ dates, onDates }: { today: string; period: string; dates: Dates | null; onPeriod: (start: string) => void; onDates: (dates: Dates) => void }) {
  return <DateRange dates={dates ?? { from: '', to: '' }} onChange={onDates} />;
}

/** From and To. The roadmap follows as soon as both make a usable range; what is being typed stays in the fields. */
function DateRange({ dates, onChange }: { dates: Dates; onChange: (dates: Dates) => void }) {
  const { t } = usePrefs();
  const [draft, setDraft] = useState(dates);
  const change = (next: Dates) => {
    setDraft(next);
    const valid = parseDates(next.from, next.to);
    if (valid) onChange(valid);
  };
  const wrong = draft.from !== '' && draft.to !== '' && !parseDates(draft.from, draft.to);
  return (
    <span className="ph-dates" role="group" aria-label={t('Choose dates…')}>
      <label>{t('From')} <input type="date" className="input" value={draft.from} aria-invalid={wrong} onChange={(e) => change({ ...draft, from: e.target.value })} /></label>
      <label>{t('To')} <input type="date" className="input" value={draft.to} aria-invalid={wrong} onChange={(e) => change({ ...draft, to: e.target.value })} /></label>
      {wrong && <small role="alert">{t(draft.to < draft.from ? 'The end is before the start.' : 'Choose at most two years.')}</small>}
    </span>
  );
}
