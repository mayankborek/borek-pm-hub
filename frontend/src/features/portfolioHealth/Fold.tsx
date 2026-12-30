import { useId, useState, type ReactNode } from 'react';

/** One closed row with a count that opens to a section. The content mounts on first open, so closed rows load nothing. */
export function Fold({ title, count, children }: { title: string; count?: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const [mounted, setMounted] = useState(false);
  const id = useId();
  const toggle = () => {
    setOpen(!open);
    setMounted(true);
  };
  return (
    <section className="ph-fold">
      <h2>
        <button type="button" aria-expanded={open} aria-controls={id} onClick={toggle}>
          <span>{title}</span>
          {count && <span className="ph-fold-count">{count}</span>}
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
        </button>
      </h2>
      <div id={id} className="ph-fold-body" hidden={!open}>{mounted && children}</div>
    </section>
  );
}
