import { useProjectContext } from '@/features/client/ClientProjectLayout';
import { ProjectOfferPage } from '@/features/preProjects/PreProjectsPages';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { dateText } from './amUi';
import '@/features/projects/projectOverview.css';

/** Project Offer tab: the shared offer page (view only, the server decides) and the project the offer belongs to. */
export function AmOfferPage() {
  const { project } = useProjectContext();
  const { t, lang } = usePrefs();
  const facts: [string, string][] = [
    ['Client', project.organisation ?? '-'],
    ['Project name', project.name],
    ['Project code', project.code],
    ['Start', dateText(lang, project.startDate)],
    ['Target end', dateText(lang, project.dueDate)],
    ['Project Manager', project.projectManager ?? t('Not assigned')],
    ['Team members', String(project.teamSize ?? '-')],
  ];
  return (
    <>
      <ProjectOfferPage />
      <div className="dov am-offer-project">
        <section className="dov-card" aria-labelledby="am-offer-project">
          <div className="dov-card-head"><h2 id="am-offer-project">{t('Project details')}</h2></div>
          <dl className="dov-details">
            {facts.map(([label, value]) => <div key={label}><dt>{t(label)}</dt><dd>{value}</dd></div>)}
          </dl>
        </section>
      </div>
    </>
  );
}
