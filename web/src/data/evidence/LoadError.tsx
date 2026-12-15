import { describeError, isDataError } from '../../features/data/errors';
import { AccessLock } from '../common/AccessLock';
import { DataUnavailable } from '../common/DataUnavailable';
import { EmptyState } from '../common/EmptyState';

/**
 * What a page shows when its read failed, by the error's code: the data engine down (try again), outside the person's
 * access (a lock), gone (deleted, or never there), or the error's sentence. Used by Evidence and Admin pages.
 */
export function LoadError({ error, onRetry, what = 'This' }: { error: unknown; onRetry?: () => void; what?: string }) {
  if (isDataError(error, 'data_unavailable') || isDataError(error, 'network')) return <DataUnavailable onRetry={onRetry} />;
  if (isDataError(error, 'forbidden') || isDataError(error, 'out_of_scope')) return <AccessLock title="Outside your access">{describeError(error)}</AccessLock>;
  if (isDataError(error, 'not_found')) return <EmptyState title={`${what} is not here`}>It may have been deleted, or it is outside your access.</EmptyState>;
  return (
    <p className="di-alert" role="alert">
      {describeError(error)}
    </p>
  );
}
