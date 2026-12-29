import { useId, useState } from 'react';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Icon } from './icons';

/** The server's limit for one file. */
const MAX_MB = 25;
const same = (a: File, b: File) => a.name === b.name && a.size === b.size && a.lastModified === b.lastModified;

/** Files to send with a form: drop them or choose them, one after another, and take each one off again. */
export function FilePicker({ label, files, max, disabled, onChange }: { label: string; files: File[]; max: number; disabled?: boolean; onChange: (files: File[]) => void }) {
  const { t, lang } = usePrefs();
  const id = useId();
  const [over, setOver] = useState(false);
  const [note, setNote] = useState('');
  const full = files.length >= max;
  const size = (bytes: number) => {
    const mb = bytes >= 1024 * 1024;
    return `${(bytes / (mb ? 1024 * 1024 : 1024)).toLocaleString(lang, { maximumFractionDigits: mb ? 1 : 0, minimumFractionDigits: 0 })} ${mb ? 'MB' : 'KB'}`;
  };

  const add = (picked: File[]) => {
    if (disabled) return;
    const fresh = picked.filter((f) => !files.some((x) => same(x, f)));
    const fits = fresh.filter((f) => f.size <= MAX_MB * 1024 * 1024);
    const next = [...files, ...fits].slice(0, max);
    const big = fresh.filter((f) => !fits.includes(f)).map((f) => f.name);
    setNote(
      [
        big.length > 0 && t('Larger than {n} MB: {files}', { n: MAX_MB, files: big.join(', ') }),
        files.length + fits.length > max && t('Only {n} files can be added.', { n: max }),
      ].filter(Boolean).join(' '),
    );
    onChange(next);
  };

  return (
    <div className="fp">
      <span className="fp-label" id={id}>{t(label)}</span>
      {!full && (
        <label
          className={over ? 'fp-drop over' : 'fp-drop'}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); add(Array.from(e.dataTransfer.files)); }}
        >
          <input type="file" multiple disabled={disabled} aria-labelledby={id} onChange={(e) => { add(Array.from(e.target.files ?? [])); e.target.value = ''; }} />
          <Icon name="file" />
          <span>
            {t('Drop files here, or')} <b>{t('browse files')}</b>
            <small>{t('Up to {n} files, {mb} MB each', { n: max, mb: MAX_MB })}</small>
          </span>
        </label>
      )}
      {files.length > 0 && (
        <ul>
          {files.map((f) => (
            <li key={`${f.name}-${f.size}-${f.lastModified}`}>
              <Icon name="file" />
              <span>{f.name}</span>
              <small>{size(f.size)}</small>
              <button type="button" disabled={disabled} aria-label={t('Remove {name}', { name: f.name })} onClick={() => { setNote(''); onChange(files.filter((x) => x !== f)); }}>×</button>
            </li>
          ))}
        </ul>
      )}
      {note && <p role="alert">{note}</p>}
    </div>
  );
}
