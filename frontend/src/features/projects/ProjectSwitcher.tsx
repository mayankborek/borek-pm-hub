import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { usePrefs } from '@/shared/prefs/PrefsContext';
import type { ClientProject } from '@/features/client/types';
import { PmIcon } from './pmIcons';

/** Project name with a menu to jump to another project. */
export function ProjectSwitcher({ current, projects, to }: { current: ClientProject; projects: ClientProject[]; to: (id: string) => string }) {
  const { t } = usePrefs();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', close);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', close);
    };
  }, [open]);

  return (
    <div className="ptitle pswitch" ref={ref}>
      <h1 className="page-title">{current.name}</h1>
      <button type="button" aria-haspopup="true" aria-expanded={open} aria-label={t('Switch project')} onClick={() => setOpen((v) => !v)}><PmIcon name="chevron" /></button>
      {open && (
        <nav aria-label={t('Projects')}>
          {projects.map((p) => (
            <Link key={p.id} to={to(p.id)} aria-current={p.id === current.id} onClick={() => setOpen(false)}>{p.name}</Link>
          ))}
        </nav>
      )}
    </div>
  );
}
