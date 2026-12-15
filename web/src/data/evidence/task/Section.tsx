import { ChevronDown } from 'lucide-react';
import { useId, useState, type ReactNode } from 'react';

/** A collapsible section of the task page (Brain's `dsec`): a heading button, an optional count, the body. */
export function Section({ title, count, actions, children, defaultOpen = true }: { title: string; count?: ReactNode; actions?: ReactNode; children: ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  return (
    <section className={`di-dsec${open ? '' : ' closed'}`} aria-labelledby={`${id}-h`}>
      <div className="di-dsec-h">
        <button type="button" id={`${id}-h`} aria-expanded={open} aria-controls={`${id}-b`} onClick={() => setOpen((v) => !v)}>
          <ChevronDown size={15} aria-hidden="true" />
          <span>{title}</span>
        </button>
        {count !== undefined && count !== null ? <span className="di-dsec-n di-num">{count}</span> : null}
        {actions ? <span className="di-dsec-r">{actions}</span> : null}
      </div>
      {open ? (
        <div className="di-dsec-b" id={`${id}-b`}>
          {children}
        </div>
      ) : null}
    </section>
  );
}
