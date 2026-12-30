import type { ReactNode } from 'react';
import { addDays, dayNumber, isoOf, mondayOf, monthDay } from '@/features/portfolioHealth/weeks';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import '@/features/milestones/milestones.css';
import './offerReview.css';

export interface GanttMilestone {
  title: string;
  due: string | null;
}
export interface GanttLane {
  key: string;
  start: string | null;
  end: string | null;
  /** The name column: what the lane is, its dates and where it is from. */
  head: ReactNode;
  name: string;
  /** Instead of a bar, when there is a phase that can not be drawn. */
  gap?: string;
  milestones: GanttMilestone[];
}

const TICK = 76;
const LABEL_MAX = 180;

/** The visible time: whole weeks for a short plan, else whole months, with fewer dates on a long one. */
function scale(dates: string[], lang: string) {
  const days = dates.map(dayNumber);
  const first = isoOf(Math.min(...days));
  const last = isoOf(Math.max(...days));
  if (dayNumber(last) - dayNumber(first) <= 70) {
    const from = mondayOf(first);
    const to = addDays(mondayOf(last), 7);
    const ticks = Array.from({ length: (dayNumber(to) - dayNumber(from)) / 7 }, (_, i) => addDays(from, i * 7));
    return { from, to, ticks: ticks.map((d) => ({ d, label: monthDay(d, lang) })) };
  }
  const [y, m] = first.split('-').map(Number);
  const [y2, m2] = last.split('-').map(Number);
  const months = (y2 - y) * 12 + m2 - m + 1;
  const step = [1, 3, 6, 12, 24, 60, 120, 300].find((s) => months / s <= 18) ?? 1200;
  const at = (i: number) => new Date(Date.UTC(y, m - 1 + i, 1)).toISOString().slice(0, 10);
  const label = (d: string) => new Date(`${d}T00:00:00Z`).toLocaleDateString(lang, { year: 'numeric', timeZone: 'UTC', ...(step < 12 && { month: 'short' }) });
  return { from: at(0), to: at(months), ticks: Array.from({ length: Math.ceil(months / step) }, (_, i) => at(i * step)).map((d) => ({ d, label: label(d) })) };
}

/**
 * The plan of an offer: a bar per phase and its milestones as named diamonds on the same row (CR 1), in the look of the
 * project roadmap (milestones/milestones.css). That one needs every date and shows progress; an offer may lack dates and
 * has no progress. `range`: further dates to keep in view (start and end of the project).
 */
export function OfferGantt({ lanes, range }: { lanes: GanttLane[]; range: (string | null)[] }) {
  const { t, lang } = usePrefs();
  const drawn = lanes.flatMap((l) => [...(l.gap ? [] : [l.start, l.end]), ...l.milestones.map((m) => m.due)]).filter((d) => d !== null);
  const undated = lanes.reduce((n, l) => n + l.milestones.filter((m) => !m.due).length, 0);
  const view = drawn.length ? scale([...drawn, ...range.filter((d) => d !== null)], lang) : null;
  const width = view ? Math.max(420, view.ticks.length * TICK) : 0;
  const share = (day: number) => (view ? (day - dayNumber(view.from)) / (dayNumber(view.to) - dayNumber(view.from)) : 0);
  const pct = (n: number) => `${n * 100}%`;

  /** Every name next to its diamond; one that would touch another goes a line lower. Worked out for the narrowest track. */
  const place = (milestones: GanttMilestone[]) => {
    const ends: { from: number; to: number }[][] = [];
    return milestones
      .filter((m) => m.due !== null)
      .sort((a, b) => a.due!.localeCompare(b.due!))
      .map((m) => {
        const x = share(dayNumber(m.due!) + 0.5);
        const w = Math.min(LABEL_MAX, m.title.length * 6.6 + 10);
        const left = x * width + w > width;
        const box = left ? { from: x * width - w, to: x * width + 8 } : { from: x * width - 8, to: x * width + w };
        let line = ends.findIndex((row) => row.every((b) => box.from >= b.to || box.to <= b.from));
        if (line < 0) line = ends.push([]) - 1;
        ends[line].push(box);
        return { ...m, due: m.due!, x, left, line };
      });
  };

  return (
    <>
      <div className="offer-gantt" role="region" aria-label={t('Timeline of the offer')} tabIndex={view ? 0 : undefined}>
        <div className="ms-chart" style={{ '--offer-track': `${width}px` } as React.CSSProperties}>
          {view && (
            <div className="ms-axis" aria-hidden="true">
              <div className="ms-axis-gap" />
              <div className="ms-dates">{view.ticks.map(({ d, label }) => <span key={d} className="tick" style={{ left: pct(share(dayNumber(d))) }}>{label}</span>)}</div>
            </div>
          )}
          {lanes.map((l) => {
            const marks = place(l.milestones);
            const lines = Math.max(0, ...marks.map((m) => m.line + 1));
            return (
              <section className="ms-group" key={l.key} aria-label={l.name}>
                <div className="ms-grow ms-phase">
                  <div className="ms-gname">{l.head}</div>
                  <div className="ms-gtrack" style={{ minHeight: 34 + lines * 17 }}>
                    {view?.ticks.map(({ d }) => <i className="ms-grid" key={d} style={{ left: pct(share(dayNumber(d))) }} />)}
                    {l.gap ? (
                      <span className="offer-gap">{l.gap}</span>
                    ) : l.start && l.end && (
                      <div className="ms-bar" title={l.name} style={{ left: pct(share(dayNumber(l.start))), width: pct(share(dayNumber(l.end) + 1) - share(dayNumber(l.start))) }} />
                    )}
                    {marks.map((m, i) => (
                      <span key={i}>
                        <i className="ms-diamond" style={{ left: pct(m.x) }} title={`${m.title} · ${monthDay(m.due, lang)}`} />
                        <span className={`offer-mark${m.left ? ' is-left' : ''}`} style={{ left: pct(m.x), top: 32 + m.line * 17 }} title={m.title}>{m.title}</span>
                      </span>
                    ))}
                  </div>
                </div>
              </section>
            );
          })}
        </div>
      </div>
      {undated > 0 && <p className="pp-muted">{t(undated === 1 ? '1 milestone has no date and is only in the table.' : '{n} milestones have no date and are only in the table.', { n: undated })}</p>}
    </>
  );
}
