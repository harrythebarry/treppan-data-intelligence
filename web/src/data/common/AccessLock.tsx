import { Lock } from 'lucide-react';
import type { ReactNode } from 'react';

/** Shown in place of anything the person's access does not cover (a 403, or a figure outside scope). */
export function AccessLock({ children, title = 'Outside your data access' }: { children?: ReactNode; title?: string }) {
  return (
    <div className="di-lock" role="note">
      <Lock size={16} aria-hidden="true" />
      <span>
        {title}
        {children ? <span className="di-small di-muted"> · {children}</span> : null}
      </span>
    </div>
  );
}
