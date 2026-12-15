import type { Load } from '../../features/data/types';

/** The data date. A stale load shows its date in amber, and says so in words. */
export function Stale({ load, children }: { load: Load; children?: string }) {
  return (
    <span className={`di-fresh${load.stale ? ' stale' : ''}`}>
      <i aria-hidden="true" />
      Data as of {load.label}
      {load.stale ? ' · stale' : ''}
      {children ? ` · ${children}` : ''}
    </span>
  );
}
