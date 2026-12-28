import { LOGIN_STRINGS, type Lang } from './loginStrings';

/** EN / DE switch in the corner of the sign-in screens. */
export function LangSwitch({ lang, onChange }: { lang: Lang; onChange: (l: Lang) => void }) {
  return (
    <div className="lang" role="group" aria-label={LOGIN_STRINGS[lang].language}>
      {([['en', 'English'], ['de', 'Deutsch']] as const).map(([value, name]) => (
        <button key={value} type="button" lang={value} aria-label={name} aria-pressed={lang === value} onClick={() => onChange(value)}>
          {value.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
