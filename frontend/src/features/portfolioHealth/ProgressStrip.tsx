import { usePrefs } from '@/shared/prefs/PrefsContext';
import { HealthStatus, useProgressText, useWhy } from './HealthStatus';
import type { HealthRow } from './portfolioHealthApi';
import { ProjectName } from './ProjectName';

/** Done against planned per project: the bar is the done share, the upright mark is where the plan says it should be today. */
export function ProgressStrip({ rows, today }: { rows: HealthRow[]; today: string }) {
  const { t } = usePrefs();
  const progressText = useProgressText();
  const why = useWhy();
  if (rows.length === 0) return null;
  return (
    <section className="ph-card" aria-label={t('Progress')}>
      <div className="rm-strip-clip">
        <ul className="rm-strip">
          {rows.map((row) => (
            <li key={row.project_id}>
              <strong><ProjectName id={row.project_id} name={row.name} /></strong>
              <HealthStatus level={row.health.level} />
              <div className="rm-meter" aria-hidden="true">
                <i style={{ width: `${row.progress ?? 0}%` }} />
                {row.planned_progress !== null && <b style={{ left: `${row.planned_progress}%` }} />}
              </div>
              <span className="rm-progress">{progressText(row)}</span>
              <span className="rm-why">{why(row, today)}</span>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
