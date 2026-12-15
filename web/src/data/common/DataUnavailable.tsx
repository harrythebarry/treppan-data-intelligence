import { CloudOff } from 'lucide-react';
import { Button } from './Button';

/** The data engine did not answer (503): shown on the widget only; Brain and the rest of the page carry on. */
export function DataUnavailable({ onRetry }: { onRetry?: () => void }) {
  return (
    <div className="di-lock" role="status">
      <CloudOff size={16} aria-hidden="true" />
      <span className="di-grow">Data unavailable. The data engine did not answer.</span>
      {onRetry ? (
        <Button size="sm" variant="ghost" onClick={onRetry}>
          Try again
        </Button>
      ) : null}
    </div>
  );
}
