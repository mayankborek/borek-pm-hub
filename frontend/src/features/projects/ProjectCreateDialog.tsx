import { usePrefs } from '@/shared/prefs/PrefsContext';
import { ProjectCreatePage } from './ProjectFormPage';
import './pmProjects.css';

/** "Create new project" as a popup, opened from the PM dashboard and the Projects page. */
export function ProjectCreateDialog({ onClose }: { onClose: () => void }) {
  const { t } = usePrefs();
  return (
    <div className="project-create-modal" role="dialog" aria-modal="true" aria-label={t('Create new project')}>
      <button className="project-create-backdrop" type="button" aria-label={t('Close')} onClick={onClose} />
      <div className="project-create-modal-panel">
        <button className="project-create-close" type="button" aria-label={t('Close')} onClick={onClose}>×</button>
        <ProjectCreatePage onCancel={onClose} />
      </div>
    </div>
  );
}
