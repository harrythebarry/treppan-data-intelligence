import { ChartLine, MessageSquare, X } from 'lucide-react';
import { useCallback, useRef, useState } from 'react';
import type { BrainTask } from '../../../features/data/evidence.repository';
import { inBrain } from '../../../features/data/http/evidence';
import type { DataAttachmentInput } from '../../../features/data/types';
import { Button } from '../../common/Button';
import { useToast } from '../../common/toast';
import { useRepos } from '../../context';
import { useDataResource, usePeople } from '../../useData';
import { Avatar } from '../Avatar';
import { whenLabel } from '../labels';
import { useReturnFocus } from '../useReturnFocus';
import { DataCard } from '../../rooms/DataCard';
import { AddDataSheet } from './AddDataSheet';
import { CommentItem } from './CommentItem';

type Tab = 'comments' | 'all';

/** The task's Activity column (Brain's): Comments (with data) and All activity; the composer posts with ⌘↵ or Ctrl↵. A task Brain holds keeps its comments there: only what happened to its evidence shows. */
export function ActivityPane({ task }: { task: BrainTask }) {
  const { evidence } = useRepos();
  const toast = useToast();
  const { nameOf, personOf } = usePeople();
  const live = inBrain(task);
  const [chosen, setTab] = useState<Tab>('comments');
  const tab = live ? 'all' : chosen;
  const [text, setText] = useState('');
  const [data, setData] = useState<DataAttachmentInput | null>(null);
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  /* Set in the same tick as the first ⌘↵, so a second press before React re-renders cannot post again. */
  const posting = useRef(false);
  const sheetFocus = useReturnFocus();
  const preview = useCallback((spec: DataAttachmentInput) => evidence.previewData(spec), [evidence]);
  const attached = useDataResource(data ? `evidence:embed:${data.widget}:${data.mode}:${data.days ?? 0}` : null, () => (data ? evidence.previewData(data) : Promise.reject(new Error('none'))));

  const post = async () => {
    if (posting.current || (!text.trim() && !data)) return;
    posting.current = true;
    setBusy(true);
    const sent = { text, data };
    /* Cleared at once, so the same words cannot go twice; put back if posting fails. */
    setText('');
    setData(null);
    try {
      await evidence.comment(task.id, { text: sent.text, ...(sent.data ? { data: sent.data } : {}) });
      toast.show('Comment posted');
    } catch (e) {
      setText(sent.text);
      setData(sent.data);
      toast.error(e);
    } finally {
      posting.current = false;
      setBusy(false);
    }
  };

  const activity = [...task.activity].reverse();
  return (
    <aside className="di-dp-s" aria-label="Activity">
      <div className="di-dp-sh">Activity</div>
      {live ? null : (
        <div className="di-dp-seg" role="tablist" aria-label="Activity">
          {(
            [
              ['comments', 'Comments'],
              ['all', 'All activity'],
            ] as const
          ).map(([v, l]) => (
            <button key={v} type="button" role="tab" id={`di-act-${v}`} aria-controls="di-act-panel" aria-selected={tab === v} className={tab === v ? 'on' : ''} onClick={() => setTab(v)}>
              {l}
              {v === 'comments' && task.comments.length ? <span className="di-dp-segn">{task.comments.length}</span> : null}
            </button>
          ))}
        </div>
      )}
      <div className="di-dp-sb" id="di-act-panel" {...(live ? {} : { role: 'tabpanel', 'aria-labelledby': `di-act-${tab}` })}>
        {tab === 'comments' ? (
          task.comments.length ? (
            task.comments.map((c) => <CommentItem key={c.id} task={task} comment={c} />)
          ) : (
            <div className="di-empty">
              <MessageSquare size={18} aria-hidden="true" />
              <b>No comments yet</b>
              <button type="button" className="di-linkbtn" onClick={() => setTab('all')}>
                Show all activity
              </button>
            </div>
          )
        ) : (
          <ol className="di-stack" aria-label="All activity, newest first">
            {activity.map((a) => (
              <li key={a.id} className="di-dpa">
                <Avatar id={a.actor} person={personOf(a.actor)} size="md" />
                <div className="di-dpa-c">
                  <div className="di-dpa-h">
                    <b>{nameOf(a.actor)}</b>
                    <span>{whenLabel(a.at)}</span>
                  </div>
                  <p>{a.text}</p>
                </div>
              </li>
            ))}
          </ol>
        )}
      </div>
      {tab === 'comments' && task.may.comment ? (
        <div className="di-dp-sf">
          <form
            className="di-stack"
            onSubmit={(e) => {
              e.preventDefault();
              void post();
            }}
          >
            <label className="di-sr" htmlFor="di-cm">
              Write a comment
            </label>
            <textarea
              id="di-cm"
              className="di-ta"
              rows={3}
              placeholder="Write a comment…"
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
                  e.preventDefault();
                  void post();
                }
              }}
            />
            {data ? (
              <div className="di-ev-att">
                <span className="di-note">Data in this comment</span>
                {attached.data ? <DataCard data={attached.data} /> : <div className="di-skel" style={{ height: 60 }} aria-hidden="true" />}
                <button type="button" className="di-iconbtn xs di-ev-attx" aria-label="Remove the data from this comment" title="Remove" onClick={() => setData(null)}>
                  <X size={13} aria-hidden="true" />
                </button>
              </div>
            ) : null}
            <div className="di-row center tight">
              <Button
                size="sm"
                icon={<ChartLine size={14} aria-hidden="true" />}
                onClick={() => {
                  sheetFocus.remember();
                  setAdding(true);
                }}
              >
                {data ? 'Change data' : 'Add data'}
              </Button>
              <span className="di-note di-grow">⌘↵ to post</span>
              <Button size="sm" type="submit" variant="primary" disabled={busy || (!text.trim() && !data)}>
                Comment
              </Button>
            </div>
          </form>
        </div>
      ) : null}
      {adding ? (
        <AddDataSheet
          onOpenChange={(o) => {
            setAdding(o);
            if (!o) sheetFocus.restore(() => document.getElementById('di-cm'));
          }}
          initial={data}
          preview={preview}
          onAdd={setData}
        />
      ) : null}
    </aside>
  );
}
