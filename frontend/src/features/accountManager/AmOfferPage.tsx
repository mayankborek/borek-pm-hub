import { useProjectContext } from '@/features/client/ClientProjectLayout';
import { ProjectOfferPage } from '@/features/preProjects/PreProjectsPages';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import { dateText } from './amUi';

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
      <div className="pp pp-embedded pp-project">
        <section className="pp-card" aria-label={t('Project details')}>
          <header className="pp-card-head"><h3>{t('Project details')}</h3></header>
          <dl className="pp-dl">
            {facts.map(([label, value]) => <div key={label}><dt>{t(label)}</dt><dd>{value}</dd></div>)}
          </dl>
        </section>
      </div>
    </>
  );
}
