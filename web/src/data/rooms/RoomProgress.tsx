import { Check } from 'lucide-react';
import type { Room } from '../../features/data/types';
import { progressOf, STEPS } from './rules';

const SR = { done: ', done', now: ', current step', skipped: ', skipped: no decision was proposed', todo: ', not yet' } as const;

/** Opened → Discussing → Decision proposed → Closed, in words as well as marks. */
export function RoomProgress({ room }: { room: Pick<Room, 'state' | 'decision' | 'recorded'> }) {
  const status = progressOf(room);
  return (
    <ol className="di-room-steps" aria-label="Room progress">
      {STEPS.map((s, i) => {
        const st = status[i];
        const cls = st === 'done' ? 'done' : st === 'now' ? 'now' : st === 'skipped' ? 'skipped' : '';
        return (
          <li key={s} className={cls} aria-current={st === 'now' ? 'step' : undefined}>
            <i aria-hidden="true">{st === 'done' || (st === 'now' && i === STEPS.length - 1) ? <Check size={11} /> : null}</i>
            <span>{st === 'skipped' ? `${s} (skipped)` : s}</span>
            <span className="di-sr">{SR[st]}</span>
          </li>
        );
      })}
    </ol>
  );
}
