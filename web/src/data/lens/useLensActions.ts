/**
 * What can be done to a lens, wired to the repository, the confirm dialog and the toasts: approve, reject (Undo),
 * pause, resume, delete (Undo; its open signals close as "lens removed"), subscribe and unsubscribe (Undo).
 * Toasts name the lens, never a figure.
 */
import { useCallback, useMemo } from 'react';
import type { Lens, LensSubscription, Signal } from '../../features/data/types';
import { useToast } from '../common/toast';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { isInHand } from './signals';

/** Whether the person may change a lens: the manage right, or they made it. */
export const mayChangeLens = (lens: Pick<Lens, 'createdBy'>, canManage: boolean, me: string | undefined): boolean => canManage || (!!me && lens.createdBy === me);

/** Signals a delete closes: every one still open, acknowledged or snoozed. */
export const closedByDelete = (lens: Pick<Lens, 'id'>, signals: readonly Signal[]): Signal[] => signals.filter((s) => s.lens === lens.id && isInHand(s));

export function useLensActions() {
  const { lens: repo } = useRepos();
  const toast = useToast();
  const softDelete = useSoftDelete();
  const { can, me } = usePersona();
  const canManage = can('lensManage');

  const run = useCallback(
    async (write: () => Promise<unknown>, done: string) => {
      try {
        await write();
        toast.show(done);
        return true;
      } catch (e) {
        toast.error(e);
        return false;
      }
    },
    [toast],
  );

  const approve = useCallback((l: Lens) => run(() => repo.approveLens(l.id, l.version), `“${l.name}” approved. It runs from the next load`), [repo, run]);
  const pause = useCallback((l: Lens) => run(() => repo.pauseLens(l.id, l.version), `“${l.name}” paused: no new signals until you resume it`), [repo, run]);
  const resume = useCallback((l: Lens) => run(() => repo.resumeLens(l.id, l.version), `“${l.name}” resumed from the next load`), [repo, run]);

  const reject = useCallback(
    (l: Lens) =>
      softDelete({
        confirm: { title: `Reject “${l.name}”?`, body: 'The proposal is removed and its proposer is told. You can undo this, or restore it from Recently deleted for 30 days.', lost: ['The proposed lens and its settings'], confirmLabel: 'Reject proposal' },
        remove: () => repo.rejectLens(l.id, l.version),
        restore: () => repo.restoreLens(l.id),
        done: `Lens “${l.name}” rejected`,
      }),
    [repo, softDelete],
  );

  const remove = useCallback(
    (l: Lens, signals: readonly Signal[], subs: readonly LensSubscription[]) => {
      const n = closedByDelete(l, signals).length;
      const w = subs.filter((s) => s.lens === l.id).length;
      return softDelete({
        confirm: {
          title: `Delete the lens “${l.name}”?`,
          body: 'It stops watching its KPI from the next load. Signals it raised keep their history. You can undo this, or restore it from Recently deleted for 30 days.',
          lost: [
            n ? `${n} ${n === 1 ? 'signal closes' : 'signals close'} as “Lens removed”` : 'No signal closes: it has none open',
            ...(w ? [`${w} ${w === 1 ? 'widget stops' : 'widgets stop'} showing its signals`] : []),
          ],
          confirmLabel: 'Delete lens',
        },
        remove: () => repo.removeLens(l.id, l.version),
        restore: () => repo.restoreLens(l.id),
        done: `Lens “${l.name}” deleted${n ? ` · ${n === 1 ? 'one signal' : 'its signals'} closed as “Lens removed”` : ''}`,
      });
    },
    [repo, softDelete],
  );

  const subscribe = useCallback(
    async (l: Lens, widget: string) => {
      try {
        await repo.subscribe(l.id, widget);
        toast.show(`Subscribed to “${l.name}”: its signals show on the KPI’s widget`, { link: { label: 'My watches', to: dataPaths.watches } });
        return true;
      } catch (e) {
        toast.error(e);
        return false;
      }
    },
    [repo, toast],
  );

  const unsubscribe = useCallback(
    (l: Pick<Lens, 'id' | 'name'>, subs: readonly LensSubscription[]) => {
      const mine = subs.filter((s) => s.lens === l.id);
      return softDelete({
        confirm: {
          title: `Unsubscribe from “${l.name}”?`,
          body: 'Its signals stop showing on your widgets. The lens keeps running for everyone else.',
          lost: [`${mine.length} ${mine.length === 1 ? 'widget subscription' : 'widget subscriptions'}`],
          confirmLabel: 'Unsubscribe',
        },
        remove: async () => {
          for (const s of mine) await repo.unsubscribe(s.lens, s.widget);
        },
        restore: async () => {
          for (const s of mine) await repo.subscribe(s.lens, s.widget);
        },
        done: `Unsubscribed from “${l.name}”`,
      });
    },
    [repo, softDelete],
  );

  return useMemo(
    () => ({ canManage, me: me?.id, mayChange: (l: Lens) => mayChangeLens(l, canManage, me?.id), approve, reject, pause, resume, remove, subscribe, unsubscribe }),
    [canManage, me, approve, reject, pause, resume, remove, subscribe, unsubscribe],
  );
}
