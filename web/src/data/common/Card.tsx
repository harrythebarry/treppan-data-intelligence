import type { ReactNode } from 'react';

/** A surface. With `title`, a header row (title, optional `meta` text and `actions`) over the body. */
export function Card({ title, meta, actions, pad, children, label, className }: { title?: ReactNode; meta?: ReactNode; actions?: ReactNode; pad?: boolean; children?: ReactNode; label?: string; className?: string }) {
  return (
    <section className={`di-card${pad ? ' pad' : ''}${className ? ` ${className}` : ''}`} aria-label={label}>
      {title !== undefined ? (
        <div className="di-cardhead">
          <h2 className="di-grow">{title}</h2>
          {meta !== undefined ? <span className="di-small di-muted">{meta}</span> : null}
          {actions}
        </div>
      ) : null}
      {children}
    </section>
  );
}
