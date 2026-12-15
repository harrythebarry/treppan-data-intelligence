import { useState } from 'react';
import { Link } from 'react-router-dom';
import type { BoardsExtended } from '../../features/data/http/boards';
import type { Board } from '../../features/data/types';
import { Button } from '../common/Button';
import { Card } from '../common/Card';
import { Tag } from '../common/Tag';
import { dataPaths } from '../paths';
import { sendingWords } from './extendedRules';
import { SubscribeSheet } from './SubscribeSheet';
import { useSubscriptions } from './useExtended';

/** What is sent to the person, and their weekly brief. */
export function SendingCard({ boards, x }: { boards: readonly Board[]; x: BoardsExtended }) {
  const subs = useSubscriptions(x);
  const [open, setOpen] = useState<Board | 'brief' | null>(null);
  const all = subs.data ?? [];
  const brief = all.find((s) => s.kind === 'weekly_brief');
  return (
    <Card title="Sent to you" meta="A link and directions, never figures" label="Scheduled sending">
      <div className="di-list">
        <div className="di-li">
          <span className="di-grow">
            Weekly brief {brief?.status === 'stopped' ? <Tag tone="amber">Stopped</Tag> : null}
            <div className="di-small di-muted">{brief ? sendingWords(brief) : 'What went up or down on the boards you follow, once a week.'}</div>
          </span>
          <Button size="sm" onClick={() => setOpen('brief')}>
            {brief ? 'Change' : 'Set up'}
          </Button>
        </div>
        {all
          .filter((s) => s.kind === 'board')
          .map((s) => {
            const b = boards.find((y) => y.id === s.board);
            return (
              <div key={s.id} className="di-li">
                <span className="di-grow">
                  {b ? <Link to={dataPaths.board(b.id)}>{b.title}</Link> : 'A board you can no longer open'} {s.status === 'stopped' ? <Tag tone="amber">Stopped</Tag> : null}
                  <div className="di-small di-muted">{s.status === 'stopped' && s.reason ? s.reason : sendingWords(s)}</div>
                </span>
                {b ? (
                  <Button size="sm" onClick={() => setOpen(b)} aria-label={`Change when ${b.title} is sent`}>
                    Change
                  </Button>
                ) : (
                  <Button size="sm" onClick={() => void x.unsubscribe(s.id, s.version).then(() => subs.reload())}>
                    Remove
                  </Button>
                )}
              </div>
            );
          })}
      </div>
      {open ? <SubscribeSheet board={open === 'brief' ? null : open} x={x} onClose={() => setOpen(null)} /> : null}
    </Card>
  );
}
