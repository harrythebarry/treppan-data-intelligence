import { describeError } from '../../features/data/errors';
import type { BoardsExtended } from '../../features/data/http/boards';
import type { Board } from '../../features/data/types';
import { Button } from '../common/Button';
import { useConfirm } from '../common/confirm';
import { Sheet } from '../common/Sheet';
import { Tag } from '../common/Tag';
import { usePersona } from '../persona/usePersona';
import { useDataResource, usePeople } from '../useData';
import { actionWords, layoutWords } from './extendedRules';
import type { BoardWrite } from './useBoards';

const when = (iso: string) => new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

/** Every layout the board has had, newest first. Restoring one puts its pages and tiles back; the title stays. */
export function HistorySheet({ board: b, x, write, onClose }: { board: Board; x: BoardsExtended; write: BoardWrite; onClose: () => void }) {
  const confirm = useConfirm();
  const { me } = usePersona();
  const { nameOf } = usePeople();
  const history = useDataResource(`board:${b.id}:versions:${b.version}`, () => x.versions(b.id));
  const restore = async (version: number, at: string) => {
    const ok = await confirm({
      title: 'Put this layout back?',
      body: `The pages and tiles go back to how they were on ${at}. What was added since goes to Recently deleted, and this step is in the history too, so you can undo it.`,
      confirmLabel: 'Put it back',
    });
    if (ok && (await write((v) => x.restoreVersion(b.id, version, v), 'The earlier layout is back'))) onClose();
  };
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()} title="Version history" footer={<Button onClick={onClose}>Close</Button>}>
      {history.error && !history.data ? (
        <p className="di-alert" role="alert">
          {describeError(history.error)}
        </p>
      ) : !history.data ? (
        <div className="di-skel" style={{ height: 200 }} aria-busy="true" />
      ) : (
        <ol className="di-copies">
          {history.data.map((v) => (
            <li key={v.version}>
              <span className="di-grow">
                {actionWords(v)} {v.version === b.version ? <Tag tone="blue">Now</Tag> : null}
                <div className="di-small di-muted">
                  {when(v.at)} · {v.by === me?.id ? 'you' : nameOf(v.by)} · {layoutWords(v)}
                </div>
              </span>
              {v.version !== b.version ? (
                <Button size="sm" onClick={() => void restore(v.version, when(v.at))} aria-label={`Put back the layout of ${when(v.at)}`}>
                  Put back
                </Button>
              ) : null}
            </li>
          ))}
        </ol>
      )}
    </Sheet>
  );
}
