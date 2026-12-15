import type { Lens, LensSubscription, Signal, Widget } from '../../features/data/types';
import { Button } from '../common/Button';
import { usePersona } from '../persona/usePersona';
import { useLensActions } from './useLensActions';

/**
 * A lens's actions, by its state and the person's rights: Approve and Reject a proposal (manage right); Edit, Pause or
 * Resume and Delete (manage right, or its creator); Subscribe or Unsubscribe (anyone who receives signals).
 * A lens that came with the product is paused, never deleted. Delete and Reject take the lens off the page: `onGone` says where focus goes then.
 */
export function LensActionsBar({ lens, signals, subs, widget, onEdit, onGone }: { lens: Lens; signals: readonly Signal[]; subs: readonly LensSubscription[]; widget?: Widget; onEdit: (l: Lens) => void; onGone?: () => void }) {
  const a = useLensActions();
  const { can } = usePersona();
  const subscribed = subs.some((s) => s.lens === lens.id);
  const label = (verb: string) => `${verb} ${lens.name}`;
  return (
    <div className="di-row tight di-lens-acts" role="group" aria-label={`Actions on ${lens.name}`}>
      {lens.status === 'proposed' && a.canManage ? (
        <>
          <Button size="sm" variant="primary" aria-label={label('Approve')} onClick={() => void a.approve(lens)}>
            Approve
          </Button>
          <Button size="sm" aria-label={label('Reject')} onClick={() => void a.reject(lens).then((done) => done && onGone?.())}>
            Reject
          </Button>
        </>
      ) : null}
      {a.mayChange(lens) ? (
        <>
          <Button size="sm" aria-label={label('Edit')} onClick={() => onEdit(lens)}>
            Edit
          </Button>
          {lens.status === 'active' ? (
            <Button size="sm" aria-label={label('Pause')} onClick={() => void a.pause(lens)}>
              Pause
            </Button>
          ) : lens.status === 'paused' ? (
            <Button size="sm" aria-label={label('Resume')} onClick={() => void a.resume(lens)}>
              Resume
            </Button>
          ) : null}
          {lens.shipped ? null : (
            <Button size="sm" variant="danger" aria-label={label('Delete')} onClick={() => void a.remove(lens, signals, subs).then((done) => done && onGone?.())}>
              Delete
            </Button>
          )}
        </>
      ) : null}
      {lens.status === 'proposed' && !a.canManage ? <span className="di-small di-muted">Awaiting {lens.owner}</span> : null}
      {can('lens') && lens.status !== 'proposed' ? (
        subscribed ? (
          <Button size="sm" variant="ghost" aria-label={label('Unsubscribe from')} onClick={() => void a.unsubscribe(lens, subs)}>
            Unsubscribe
          </Button>
        ) : (
          <Button size="sm" variant="ghost" aria-label={label('Subscribe to')} disabled={!widget} title={widget ? 'Show its signals on the KPI’s widget' : 'No widget shows this KPI yet'} onClick={() => widget && void a.subscribe(lens, widget.id)}>
            Subscribe
          </Button>
        )
      ) : null}
    </div>
  );
}
