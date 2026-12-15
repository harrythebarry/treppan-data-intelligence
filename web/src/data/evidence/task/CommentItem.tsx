import { Pencil, Trash2 } from 'lucide-react';
import { useRef, useState } from 'react';
import type { BrainTask, TaskComment } from '../../../features/data/evidence.repository';
import { Button } from '../../common/Button';
import { useToast } from '../../common/toast';
import { useSoftDelete } from '../../common/useSoftDelete';
import { useRepos } from '../../context';
import { usePersona } from '../../persona/usePersona';
import { DataCard } from '../../rooms/DataCard';
import { usePeople } from '../../useData';
import { Avatar } from '../Avatar';
import { whenLabel } from '../labels';

/** One comment: its author edits or deletes it (delete asks first, Undo restores); data in it shows as the reader may see it. */
export function CommentItem({ task, comment }: { task: BrainTask; comment: TaskComment }) {
  const { evidence } = useRepos();
  const toast = useToast();
  const softDelete = useSoftDelete();
  const { access } = usePersona();
  const { nameOf, personOf } = usePeople();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(comment.text);
  const [busy, setBusy] = useState(false);
  const editBtn = useRef<HTMLButtonElement>(null);
  const mine = comment.author === access?.person.id;

  const save = async () => {
    setBusy(true);
    try {
      await evidence.editComment(task.id, comment.id, text, comment.version);
      toast.show('Comment saved');
      setEditing(false);
      requestAnimationFrame(() => editBtn.current?.focus());
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };
  const article = useRef<HTMLElement>(null);
  const cancel = () => {
    setEditing(false);
    requestAnimationFrame(() => editBtn.current?.focus());
  };
  const remove = async () => {
    /* This comment leaves the list: focus goes to the next comment's first action, else the previous one's, else the composer. */
    const el = article.current;
    const sibling = (el?.nextElementSibling ?? el?.previousElementSibling) as HTMLElement | null;
    const ok = await softDelete({
      confirm: { title: 'Delete your comment?', body: 'It leaves the task’s comments. You can undo this right after; a Data admin can restore it from Recently deleted for 30 days.', lost: comment.data ? ['Its text and the data in it'] : ['Its text'], confirmLabel: 'Delete comment' },
      remove: () => evidence.deleteComment(task.id, comment.id, comment.version),
      restore: () => evidence.restoreComment(task.id, comment.id),
      done: 'Comment deleted',
    });
    if (!ok) return;
    requestAnimationFrame(() =>
      setTimeout(() => {
        const next = sibling?.isConnected ? (sibling.querySelector<HTMLElement>('button') ?? sibling) : null;
        (next ?? document.getElementById('di-cm'))?.focus();
      }, 0),
    );
  };

  return (
    <article ref={article} className="di-dpa" tabIndex={-1} aria-label={`Comment by ${nameOf(comment.author)}`}>
      <Avatar id={comment.author} person={personOf(comment.author)} size="md" />
      <div className="di-dpa-c">
        <div className="di-dpa-h">
          <b>{nameOf(comment.author)}</b>
          <span>
            {whenLabel(comment.at)}
            {comment.editedAt ? ' · edited' : ''}
          </span>
          {mine && !editing ? (
            <span className="di-dpa-x">
              <button
                ref={editBtn}
                type="button"
                className="di-iconbtn xs"
                aria-label="Edit your comment"
                title="Edit"
                onClick={() => {
                  setText(comment.text);
                  setEditing(true);
                }}
              >
                <Pencil size={13} aria-hidden="true" />
              </button>
              <button type="button" className="di-iconbtn xs" aria-label="Delete your comment" title="Delete" onClick={() => void remove()}>
                <Trash2 size={13} aria-hidden="true" />
              </button>
            </span>
          ) : null}
        </div>
        {editing ? (
          <form
            className="di-stack"
            onSubmit={(e) => {
              e.preventDefault();
              void save();
            }}
          >
            <label className="di-field">
              Edit your comment
              <textarea
                className="di-ta"
                rows={3}
                value={text}
                autoFocus
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Escape') {
                    e.preventDefault();
                    cancel();
                  }
                }}
              />
            </label>
            <div className="di-row tight end">
              <Button size="sm" onClick={cancel}>
                Cancel
              </Button>
              <Button size="sm" type="submit" variant="primary" disabled={busy}>
                Save
              </Button>
            </div>
          </form>
        ) : comment.text ? (
          <p>{comment.text}</p>
        ) : null}
        {comment.data ? <DataCard data={comment.data} /> : null}
      </div>
    </article>
  );
}
