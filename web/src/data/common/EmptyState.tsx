import type { ReactNode } from 'react';

/** What is missing and what to do about it. */
export function EmptyState({ title, children, action }: { title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="di-empty" role="status">
      <b>{title}</b>
      {children ? <span className="di-small">{children}</span> : null}
      {action}
    </div>
  );
}
