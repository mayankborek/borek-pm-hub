import { useState, type ReactNode } from 'react';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/States';
import { useRoadmap, type LaneMilestone, type LanePhase, type RoadmapLane, type RoadmapType } from './portfolioHealthApi';
import { dayNumber, monthDay, roadmapWindow } from './weeks';
import '@/features/milestones/milestones.css';

/**
 * Milestones: every project on one shared timeline. Project names run down the left, weekly dates across the top.
 * A row holds one bar per phase (solid blue = done share, light grey = not done yet) and a diamond per milestone;
 * the red line is today. Hover a bar or diamond for its name, dates and % done; opening a project name lists its
 * milestones underneath, which is also how touch screens read them. The track is fluid, so there is no horizontal
 * scroll: week labels thin out as the card narrows and the name stacks above its track on small cards.
 */
export function PortfolioRoadmap({ type, week, initialOpen }: { type: RoadmapType; week: string; initialOpen: string | null }) {
  const { t } = usePrefs();
  const [open, setOpen] = useState<string | null>(initialOpen);
  const { from, to, ticks } = roadmapWindow(week);
  const roadmap = useRoadmap({ type, from, to });

  return (
    <section className="ph-card ph-rm" aria-labelledby="ph-rm-title">
      <h2 id="ph-rm-title">{t('Milestones')}</h2>
      <p className="ph-card-sub">
        {t('Each bar is a planned piece of work from its start to its due date. The darker part shows the share that is done. Diamonds are milestones, and the red line is today. Projects without dates yet show an empty lane.')}
      </p>
      {roadmap.isError ? (
        <ErrorState title="We couldn’t load the milestones" onRetry={() => void roadmap.refetch()} />
      ) : !roadmap.data ? (
        <LoadingState title="Loading milestones" />
      ) : roadmap.data.projects.length === 0 ? (
        <EmptyState title={type === 'external' ? 'No external projects yet' : 'No internal projects yet'} />
      ) : (
        <Chart data={roadmap.data} from={from} to={to} ticks={ticks} open={open} onToggle={(id) => setOpen(open === id ? null : id)} />
      )}
    </section>
  );
}

type Data = NonNullable<ReturnType<typeof useRoadmap>['data']>;

function Chart({ data, from, to, ticks, open, onToggle }: { data: Data; from: string; to: string; ticks: string[]; open: string | null; onToggle: (id: string) => void }) {
  const { t, lang } = usePrefs();
  const start = dayNumber(from);
  const span = Math.max(dayNumber(to) + 1 - start, 1);
  const fraction = (d: string) => (dayNumber(d) - start) / span;
  const pos = (d: string) => `${Math.min(1, Math.max(0, fraction(d))) * 100}%`;
  const todayEdge = fraction(data.today) > 0.9 ? ' end' : fraction(data.today) < 0.05 ? ' begin' : '';
  const todayVisible = fraction(data.today) >= 0 && fraction(data.today) <= 1;

  // Faint weekly gridlines and the red today line, drawn in every track so they read as one line through all rows.
  const guides = (
    <>
      {ticks.map((d) => <i className="ms-grid" key={d} style={{ left: pos(d) }} />)}
      {todayVisible && <i className="ms-today" style={{ left: pos(data.today) }} />}
    </>
  );

  return (
    <>
      <div className="ms-chart">
        <div className="ms-axis">
          <div className="ms-axis-gap" />
          <div className="ms-dates">
            {ticks.map((d, i) => (
              <span key={d} className={`wk${i % 2 === 0 ? ' k2' : ''}${i % 4 === 0 ? ' k4' : ''}`} style={{ left: pos(d) }}>{monthDay(d, lang)}</span>
            ))}
            {todayVisible && <span className={`ms-today-label${todayEdge}`} style={{ left: pos(data.today) }}>{t('Today')} · {monthDay(data.today, lang)}</span>}
          </div>
        </div>
        {data.projects.map((p) => (
          <ProjectLane key={p.project_id} lane={p} pos={pos} guides={guides} expanded={open === p.project_id} onToggle={() => onToggle(p.project_id)} />
        ))}
      </div>
      <ul className="ms-legend">
        <li><i className="key blue" />{t('Done share')}</li>
        <li><i className="key soft" />{t('Not done yet')}</li>
        <li><i className="key blue dia" />{t('Milestone reached')}</li>
        <li><i className="key dia" />{t('Milestone ahead')}</li>
        <li><i className="key line" />{t('Today')}</li>
      </ul>
    </>
  );
}

const phaseShare = (p: LanePhase) => Math.round(p.status === 'completed' ? 100 : p.progress ?? 0);
const onBar = (m: LaneMilestone, phases: LanePhase[]) => phases.some((p) => m.due_date >= p.start_date && m.due_date <= p.end_date);

function ProjectLane({ lane, pos, guides, expanded, onToggle }: { lane: RoadmapLane; pos: (d: string) => string; guides: ReactNode; expanded: boolean; onToggle: () => void }) {
  const { t, lang } = usePrefs();
  const actual = lane.progress;
  const planned = lane.planned_progress;
  const behind = actual != null && planned != null && actual < planned;
  const milestones = [...lane.milestones].sort((a, b) => a.due_date.localeCompare(b.due_date));
  const range = (a: string, b: string) => `${monthDay(a, lang)} – ${monthDay(b, lang)}`;
  const diamond = (m: LaneMilestone) => {
    const cls = m.marker === 'reached' ? ` reached${onBar(m, lane.phases) ? ' onbar' : ''}` : m.marker === 'late' ? ' late' : '';
    const share = m.marker === 'reached' ? 100 : m.progress ?? 0;
    return <span key={m.id} className={`ms-diamond${cls}`} style={{ left: pos(m.due_date) }} title={`${m.name} · ${monthDay(m.due_date, lang)} · ${share}% ${t('done')}`} />;
  };

  return (
    <section className={`ms-group${expanded ? ' open' : ''}`}>
      <div className="ms-grow ms-phase">
        <div className="ms-gname">
          <button type="button" className="ms-ptoggle" aria-expanded={expanded} aria-label={t('Milestones of {name}', { name: lane.name })} onClick={onToggle}>
            <span className="ms-chev" aria-hidden="true">{expanded ? '▾' : '▸'}</span>
            <span>
              <strong>{lane.name}</strong>
              <span className={behind ? 'late' : undefined}>
                {lane.code}
                {actual != null ? ` · ${actual}%` : ''}
                {planned != null && actual != null ? ` ${t('of')} ${planned}% ${t('planned')}${behind ? ` · ${t('Behind plan')}` : ''}` : ''}
              </span>
            </span>
          </button>
        </div>
        <div className="ms-gtrack">
          {guides}
          {!lane.has_dates && <span className="ms-nodates">{t('No dates yet')}</span>}
          {lane.phases.map((p) => {
            const share = phaseShare(p);
            return (
              <div key={p.id} className="ms-bar" role="img" title={`${p.name}: ${range(p.start_date, p.end_date)} · ${share}% ${t('done')}`} aria-label={`${p.name}, ${range(p.start_date, p.end_date)}, ${share}% ${t('done')}`} style={{ left: pos(p.start_date), width: `max(6px, calc(${pos(p.end_date)} - ${pos(p.start_date)} - 2px))` }}>
                <i style={{ width: `${share}%` }} />
              </div>
            );
          })}
          {milestones.map(diamond)}
        </div>
      </div>
      {expanded && (milestones.length === 0 ? (
        <div className="ms-grow ms-mrow"><div className="ms-gname"><span>{t('No milestones in this window.')}</span></div></div>
      ) : (
        milestones.map((m) => {
          const status = m.marker === 'reached' ? t('Completed') : m.marker === 'late' ? t('Running late') : m.progress != null ? `${m.progress}%` : '';
          return (
            <div className="ms-grow ms-mrow" key={m.id}>
              <div className="ms-gname">
                <strong>{m.name}</strong>
                <span className={m.marker === 'late' ? 'late' : undefined}>{monthDay(m.due_date, lang)}{status ? ` · ${status}` : ''}</span>
              </div>
              <div className="ms-gtrack">
                {guides}
                {diamond(m)}
              </div>
            </div>
          );
        })
      ))}
    </section>
  );
}
