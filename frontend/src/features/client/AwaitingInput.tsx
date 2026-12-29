import { Link } from 'react-router-dom';
import { paths } from '@/app/routes';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { Icon } from './icons';
import type { ClientProject } from './types';

/** "Awaiting your input" on the dashboard and a project's Overview: change requests to approve and requirements to answer. Nothing waiting = no card. */
export function AwaitingInput({ projects, showProject }: { projects: ClientProject[]; showProject?: boolean }) {
  const { t } = usePrefs();
  const todo = projects.flatMap((p) => {
    const approvals = p.changeRequests.filter((c) => c.status === 'waiting_for_client');
    const answers = p.clientActions - approvals.length;
    return [
      ...approvals.map((c) => ({ key: c.id, project: p.name, title: `${c.ref} · ${c.title}`, chip: 'Your approval is needed', to: paths.clientChangeRequest(p.id, c.id) })),
      ...(answers > 0
        ? [{ key: p.id, project: p.name, title: answers === 1 ? t('1 requirement to answer') : t('{n} requirements to answer', { n: answers }), chip: 'Your answer is needed', to: paths.clientAwaitingInput }]
        : []),
    ];
  });
  if (!todo.length) return null;
  return (
    <section className="workdesk-list pm-desk-projects" aria-labelledby="client-todo">
      <div className="workdesk-controls"><h3 id="client-todo">{t('Awaiting your input')}</h3></div>
      {todo.map((item) => (
        <article className="workdesk-card pm-desk-row ch-todo" key={item.key}>
          <div className="workdesk-task-info">
            <Link className="workdesk-task" to={item.to}><strong>{item.title}</strong></Link>
            {showProject && <div className="workdesk-task-meta"><span>{item.project}</span></div>}
          </div>
          <span className="workdesk-status is-warn"><i aria-hidden="true" />{t(item.chip)}</span>
          <span className="workdesk-open" aria-hidden="true"><Icon name="arrow" /></span>
        </article>
      ))}
    </section>
  );
}
