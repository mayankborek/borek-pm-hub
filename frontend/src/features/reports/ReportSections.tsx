import { usePrefs } from '@/shared/prefs/PrefsContext';
import type { ReportSection, WrittenSection } from './reportsStaffApi';
import './reports.css';

const TONE: Record<string, string> = { green: 'ok', amber: 'warn', red: 'err', neutral: 'muted' };

/**
 * The sections of a Project status report: the same cards, in the same order, with the same status colours as the
 * Project Health report and its PDF. A card with nothing in it says "Nothing to report".
 */
export function ReportSections({ sections }: { sections: ReportSection[] }) {
  const { t } = usePrefs();
  return (
    <>
      {sections.map((s) => (
        <section key={s.key} className="rep-sec" aria-label={t(s.title)}>
          <h4>
            {t(s.title)}
            {s.status && <span className={`rep-tone ${TONE[s.colour ?? 'neutral'] ?? 'muted'}`}>{t(s.status)}</span>}
          </h4>
          {s.facts.length > 0 && (
            <dl className="rep-dl">
              {s.facts.map((f, i) => (
                <div key={`${f.label}-${i}`}>
                  <dt>{t(f.label)}</dt>
                  <dd className={f.colour ? `rep-tone ${TONE[f.colour] ?? ''}` : undefined}>{f.value}</dd>
                </div>
              ))}
            </dl>
          )}
          {s.table && (
            <div className="rep-tscroll">
              <table>
                <thead><tr>{s.table.columns.map((c) => <th key={c}>{t(c)}</th>)}</tr></thead>
                <tbody>
                  {s.table.rows.map((row, i) => <tr key={i}>{row.map((cell, j) => <td key={j} className={j === 0 ? 'rep-first' : undefined}>{cell}</td>)}</tr>)}
                </tbody>
              </table>
            </div>
          )}
          {s.facts.length === 0 && !s.table && <p className="rep-none">{t('Nothing to report')}</p>}
          {s.note && <p className="rep-tnote">{t(s.note)}</p>}
        </section>
      ))}
    </>
  );
}

/** The sections of a report written by AI, in the language it was asked for: nothing here is translated. */
export function WrittenSections({ sections }: { sections: WrittenSection[] }) {
  return (
    <>
      {sections.map((s, n) => (
        <section key={n} className="rep-sec" aria-label={s.heading}>
          <h4>{s.heading}</h4>
          <p className="rep-written">{s.text}</p>
          {s.table && (
            <div className="rep-tscroll">
              <table>
                <thead><tr>{s.table.columns.map((c, j) => <th key={j}>{c}</th>)}</tr></thead>
                <tbody>
                  {s.table.rows.map((row, i) => <tr key={i}>{row.map((cell, j) => <td key={j} className={j === 0 ? 'rep-first' : undefined}>{cell}</td>)}</tr>)}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ))}
    </>
  );
}
