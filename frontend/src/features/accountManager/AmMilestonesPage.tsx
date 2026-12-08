import { usePrefs } from '@/shared/prefs/PrefsContext';
import { useProjectContext } from '@/features/client/ClientProjectLayout';
import type { ClientMilestone } from '@/features/client/types';
import { ProjectProgress, Timeline } from '@/features/milestones/MilestonesPage';
import type { Milestone, Roadmap } from '@/features/milestones/milestonesApi';
import { dateText } from './amUi';
import '@/features/milestones/milestones.css';

const toMilestone = (m: ClientMilestone): Milestone => ({
  id: m.id,
  phase_id: null,
  code: m.code,
  name: m.name,
  due_date: m.dueDate,
  state: m.state,
  done: m.state === 'done',
  progress: m.progress,
  owner: null,
  at_risk: m.state === 'at_risk',
  client_visible: true,
  deliverable: null,
  version: 1,
});

/** Milestones tab, laid out like the PM Milestones: delivery bar and milestone diamonds on one timeline (read-only). */
export function AmMilestonesPage() {
  const { project, today } = useProjectContext();
  const { t, lang } = usePrefs();
  const milestones = [...project.milestones].sort((a, b) => a.dueDate.localeCompare(b.dueDate)).map(toMilestone);
  const dates = [project.startDate, project.dueDate, ...milestones.map((m) => m.due_date)].filter((d): d is string => !!d).sort();
  const start = project.startDate ?? dates[0] ?? null;
  const end = project.dueDate ?? dates[dates.length - 1] ?? null;
  const progress = project.progress ?? null;

  // The portal has no phases, so the whole project is drawn as one delivery bar.
  const roadmap: Roadmap = {
    today,
    range_start: start,
    range_end: end,
    phases: start && end
      ? [{
          id: 'delivery',
          name: t('Delivery'),
          start_date: start,
          end_date: end,
          status: progress === 100 ? 'completed' : today < start ? 'not_started' : 'in_progress',
          is_late: false,
          progress,
          milestones,
        }]
      : [],
    unphased_milestones: start && end ? [] : milestones,
  };

  return (
    <section className="ms" aria-label={t('Project roadmap')} style={{ marginTop: 20 }}>
      <header className="ms-head">
        <div>
          <h2>{t('Project roadmap')}</h2>
          <p>{t('Project phases and delivery milestones')}{start && end ? ` · ${dateText(lang, start)} – ${dateText(lang, end)}` : ''}</p>
        </div>
      </header>
      <ProjectProgress r={roadmap} />
      <Timeline r={roadmap} />
      <ul className="ms-legend">
        <li><i className="key blue" />{t('Completed share')}</li>
        <li><i className="key" />{t('Remaining work')}</li>
        <li><i className="key blue dia" />{t('Milestone reached')}</li>
        <li><i className="key dia" />{t('Milestone ahead')}</li>
        <li><i className="key line" />{t('Today')}</li>
      </ul>
      <p className="ms-note">{t('Phase bars show duration. Diamonds mark milestone due dates. Progress comes from linked tasks.')}</p>
    </section>
  );
}
