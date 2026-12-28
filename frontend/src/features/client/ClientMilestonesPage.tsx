import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/shared/api/client';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ErrorState, LoadingState } from '@/shared/ui/States';
import { RoadmapChart } from '@/features/milestones/MilestonesPage';
import type { Milestone, Roadmap, RoadmapPhase } from '@/features/milestones/milestonesApi';
import '@/features/milestones/milestones.css';
import { isOpenCr } from './changeRequestsApi';
import { longDate, shortDate } from './format';
import { useProjectContext } from './ClientProjectLayout';
import { MILESTONE_BADGE } from './labels';
import { Kpi } from './ui';

/** What GET /client/projects/{id}/roadmap returns: the PM's roadmap without owners, tasks, effort or notes. */
interface ApiMilestone {
  id: string;
  code: string;
  name: string;
  due_date: string;
  state: Milestone['state'];
  progress: number | null;
  phase_name: string | null;
  deliverable: string | null;
  completion_criteria: string | null;
  completed_on: string | null;
  original_due_date: string | null;
  requested_date: string | null;
}
interface ApiPhase extends Omit<RoadmapPhase, 'milestones'> {
  milestones: ApiMilestone[];
}
interface ApiRoadmap {
  today: string;
  range_start: string | null;
  range_end: string | null;
  overall_progress: number | null;
  phases: ApiPhase[];
  unphased_milestones: ApiMilestone[];
}

/** The same shape the PM's roadmap uses, so the PM's components draw it. Edit-only fields are neutral. */
const asMilestone = (m: ApiMilestone, phaseId: string | null): Milestone => ({
  id: m.id,
  phase_id: phaseId,
  code: m.code,
  name: m.name,
  due_date: m.due_date,
  state: m.state,
  done: m.state === 'done',
  progress: m.progress,
  owner: null,
  at_risk: m.state === 'at_risk',
  client_visible: true,
  deliverable: m.deliverable,
  version: 0,
});

/** Milestones tab: the PM's roadmap view, read only. A change the PM makes shows here on the next page load. */
export function ClientMilestonesPage() {
  const { project } = useProjectContext();
  const { t, lang } = usePrefs();
  const [open, setOpen] = useState<string | null>(null);
  const roadmap = useQuery({
    queryKey: ['client', 'roadmap', project.id],
    queryFn: () => api<ApiRoadmap>(`/client/projects/${project.id}/roadmap`),
    refetchOnMount: 'always',
  });

  if (roadmap.isPending) return <LoadingState title={t('Loading roadmap')} text={t('Fetching phases and milestones.')} />;
  if (roadmap.isError) return <ErrorState title={t('We couldn’t load the roadmap')} text={t('Check your connection and try again.')} onRetry={() => void roadmap.refetch()} />;

  const api_ = roadmap.data;
  const r: Roadmap = {
    today: api_.today,
    range_start: api_.range_start,
    range_end: api_.range_end,
    overall_progress: api_.overall_progress,
    phases: api_.phases.map((p) => ({ ...p, milestones: p.milestones.map((m) => asMilestone(m, p.id)) })),
    unphased_milestones: api_.unphased_milestones.map((m) => asMilestone(m, null)),
  };
  const all = [...api_.phases.flatMap((p) => p.milestones), ...api_.unphased_milestones];
  const shown = all.find((m) => m.id === open);
  const openCrs = project.changeRequests.filter((c) => isOpenCr(c.status));
  const awaiting = project.changeRequests.filter((c) => c.status === 'waiting_for_client').length;
  const range = r.range_start && r.range_end ? ` · ${shortDate(lang, r.range_start)}–${longDate(lang, r.range_end)}` : '';

  return (
    <>
      <section className="ms" aria-label={t('Project roadmap')}>
        <header className="ms-head">
          <div>
            <h2>{t('Project roadmap')}</h2>
            <p>{t('Project phases and delivery milestones')}{range}</p>
          </div>
        </header>
        <RoadmapChart
          r={r}
          onOpen={setOpen}
          openLabel="Open milestone {name}"
          note={t('Phase bars show duration. Diamonds mark milestone due dates.')}
        />
      </section>
      <div className="cp-mcards">
        <Kpi label={t('Open change requests')} value={openCrs.length} hint={t('{n} waiting for your approval', { n: awaiting })} />
      </div>
      {shown && <MilestoneInfo milestone={shown} onClose={() => setOpen(null)} />}
    </>
  );
}

/** One milestone, read only: title, phase, dates, status, deliverable and completion criteria. */
function MilestoneInfo({ milestone: m, onClose }: { milestone: ApiMilestone; onClose: () => void }) {
  const { t, lang } = usePrefs();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);

  const rows: [string, string][] = [
    [t('Reference'), m.code],
    [t('Phase'), m.phase_name ?? t('Not in a phase')],
    [t('Status'), t(MILESTONE_BADGE[m.state].label)],
    [t('Due date'), longDate(lang, m.due_date)],
    ...(m.original_due_date ? [[t('Original date'), longDate(lang, m.original_due_date)] as [string, string]] : []),
    ...(m.requested_date ? [[t('New date requested'), longDate(lang, m.requested_date)] as [string, string]] : []),
    ...(m.completed_on ? [[t('Reached on'), longDate(lang, m.completed_on)] as [string, string]] : []),
    [t('Completed share'), m.progress === null ? '–' : `${m.progress}%`],
    [t('Deliverable'), m.deliverable ?? '–'],
    [t('Completion criteria'), m.completion_criteria ?? '–'],
  ];
  return (
    <div className="ms-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="ms-dialog" role="dialog" aria-modal="true" aria-labelledby="ms-info">
        <header>
          <h3 id="ms-info">{m.name}</h3>
          <button type="button" aria-label={t('Close')} onClick={onClose}>×</button>
        </header>
        <dl className="ms-info">
          {rows.map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
        <footer><button type="button" className="btn secondary" onClick={onClose}>{t('Close')}</button></footer>
      </div>
    </div>
  );
}
