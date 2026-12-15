import { useCallback } from 'react';
import { useConfirm, type ConfirmOptions } from './confirm';
import { useToast } from './toast';

/**
 * The one way to delete (architecture 3.2): ask first and name what is lost, delete (soft), then offer Undo for
 * 10 seconds, which restores. Resolves true when it was deleted. Errors (a record, a stale version) show as a toast.
 *
 *   const softDelete = useSoftDelete();
 *   await softDelete({ confirm: {...}, remove: () => lens.removeAlert(a.id, a.version), restore: () => lens.restoreAlert(a.id), done: 'Alert deleted' });
 */
export function useSoftDelete() {
  const confirm = useConfirm();
  const toast = useToast();
  return useCallback(
    async (o: { confirm: ConfirmOptions; remove: () => Promise<unknown>; restore: () => Promise<unknown>; done: string }) => {
      if (!(await confirm(o.confirm))) return false;
      try {
        await o.remove();
      } catch (e) {
        toast.error(e);
        return false;
      }
      toast.show(o.done, { undo: () => o.restore() });
      return true;
    },
    [confirm, toast],
  );
}
