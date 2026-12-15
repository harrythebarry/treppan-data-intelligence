import { useState, type ReactNode } from 'react';
import { Button } from '../common/Button';
import { TextField } from '../common/Field';
import { useToast } from '../common/toast';

/**
 * A change that needs a reason: the reason field, the action button, the same refusal everywhere ("Every change needs a
 * reason.") and a toast on success or failure. `children` are the change's own fields, drawn above the reason.
 */
export function ReasonAction({ label, done, run, onDone, children, variant = 'primary', disabled }: { label: string; done: string; run: (reason: string) => Promise<unknown>; onDone?: () => void; children?: ReactNode; variant?: 'primary' | 'default'; disabled?: boolean }) {
  const toast = useToast();
  const [reason, setReason] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    if (!reason.trim()) {
      setError('Every change needs a reason.');
      return;
    }
    setBusy(true);
    try {
      await run(reason.trim());
      toast.show(done);
      setReason('');
      onDone?.();
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form
      className="di-ad-reason"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      {children}
      <TextField
        label="Reason"
        value={reason}
        error={error}
        placeholder="Say why"
        onChange={(e) => {
          setReason(e.target.value);
          setError(null);
        }}
      />
      <Button type="submit" variant={variant === 'primary' ? 'primary' : undefined} disabled={busy || disabled}>
        {label}
      </Button>
    </form>
  );
}
