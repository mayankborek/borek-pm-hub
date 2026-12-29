import { usePrefs } from '@/shared/prefs/PrefsContext';
import './filterSelect.css';

/** The dropdown above a list that picks what it shows. Each option is [value, label, count]; leave the count out when it is not known. */
export function FilterSelect<V extends string>({ label, options, value, onChange }: {
  label: string;
  options: readonly (readonly [V, string, number?])[];
  value: V;
  onChange: (value: V) => void;
}) {
  const { t } = usePrefs();
  return (
    <select className="filter-select" value={value} aria-label={t(label)} onChange={(e) => onChange(e.target.value as V)}>
      {options.map(([key, text, count]) => <option key={key} value={key}>{t(text)}{count === undefined ? '' : ` (${count})`}</option>)}
    </select>
  );
}
