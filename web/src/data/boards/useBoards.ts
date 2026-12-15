/**
 * Databoards' reads and the actions more than one screen uses (follow, duplicate, delete, restore).
 * Keys: `boards` (shared with "Add to a dashboard"), `board:<id>`, `boards:templates`, `boards:library`,
 * `boards:deleted`, and the foundation's `kpis`, `dimensions`, `home:summary`.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useOutletContext } from 'react-router-dom';
import { isDataError } from '../../features/data/errors';
import type { Board } from '../../features/data/types';
import type { Resource } from '../../features/data/useResource';
import { useToast } from '../common/toast';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource, usePeople } from '../useData';
import { deleteRule, plural, tileCount } from './boardRules';

/** Navigation state that asks the board to put focus on its title (after it was made, copied or opened from a template). */
export const FOCUS_TITLE = { focusTitle: true } as const;

const FIVE_MIN = 5 * 60_000;

export function useBoardList() {
  const { boards } = useRepos();
  return useDataResource('boards', () => boards.list());
}

export function useBoard(id: string) {
  const { boards } = useRepos();
  return useDataResource(`board:${id}`, () => boards.get(id));
}

export function useTemplates() {
  const { boards } = useRepos();
  return useDataResource('boards:templates', () => boards.templates(), { maxAge: FIVE_MIN });
}

/** The widget library: every tile a board can hold. */
export function useLibrary() {
  const { figures } = useRepos();
  return useDataResource('boards:library', () => figures.widgets(), { maxAge: FIVE_MIN });
}

export function useKpis() {
  const { figures } = useRepos();
  return useDataResource('kpis', () => figures.kpis(), { maxAge: FIVE_MIN });
}

export function useDimensions() {
  const { figures } = useRepos();
  return useDataResource('dimensions', () => figures.dimensions(), { maxAge: FIVE_MIN });
}

/** The active load (data date), from Home's summary. */
export function useLoad() {
  const { home } = useRepos();
  return useDataResource('home:summary', () => home.summary()).data?.load;
}

/** What the boards module gives its pages: open the "New board" sheet. */
export interface BoardsOutlet {
  openNew(): void;
}

export function useBoardsOutlet(): BoardsOutlet {
  return useOutletContext<BoardsOutlet>();
}

/** Writes to one board, one at a time, each with the board's latest version. */
export interface BoardWrite {
  /**
   * A change: it runs after the board's earlier writes, with the version the last one answered, and shows the board
   * it answers at once. A failure is a toast; a stale version reloads the board so the next try starts from what is there.
   */
  (write: (version: number) => Promise<Board>, done?: string): Promise<Board | null>;
  /** A delete (a page, a tile), in turn with the other writes; the board is read again after it for its new version. */
  removal<T>(remove: (version: number) => Promise<T>): Promise<T>;
}

/** One board's writes in a queue: each starts after the one before, with the latest version known. */
class BoardQueue {
  private tail: Promise<unknown> = Promise.resolve();
  private latest: Board | undefined;
  /** A board read or answered: kept when it is newer than what the queue knows. */
  seen(b: Board | undefined): void {
    if (b && (!this.latest || b.id !== this.latest.id || b.version > this.latest.version)) this.latest = b;
  }
  get id(): string | undefined {
    return this.latest?.id;
  }
  run<T>(step: (version: number) => Promise<T>): Promise<T> {
    const out = this.tail.then(() => step(this.latest?.version ?? 0));
    this.tail = out.catch(() => undefined);
    return out;
  }
}

/**
 * Board writes in turn. Two quick clicks (move a tile twice) each start from the version the one before answered, so
 * the person's own earlier change is never reported as "someone changed this".
 */
export function useBoardWrite(board: Resource<Board>): BoardWrite {
  const toast = useToast();
  const { boards } = useRepos();
  const [queue] = useState(() => new BoardQueue());
  useEffect(() => queue.seen(board.data), [queue, board.data]);

  const write = useCallback(
    async (fn: (version: number) => Promise<Board>, done?: string): Promise<Board | null> => {
      try {
        const next = await queue.run(async (v) => {
          const b = await fn(v);
          queue.seen(b);
          return b;
        });
        await board.mutate(next);
        if (done) toast.show(done);
        return next;
      } catch (e) {
        toast.error(e);
        if (isDataError(e, 'version_conflict') || isDataError(e, 'not_found')) void board.reload();
        return null;
      }
    },
    [board, queue, toast],
  );
  const removal = useCallback(
    <T,>(remove: (version: number) => Promise<T>): Promise<T> =>
      queue.run(async (v) => {
        const out = await remove(v);
        const id = queue.id;
        if (id) {
          try {
            const fresh = await boards.get(id);
            queue.seen(fresh);
            await board.mutate(fresh);
          } catch {
            /* the board reloads on the next revalidation */
          }
        }
        return out;
      }),
    [board, boards, queue],
  );
  return useMemo((): BoardWrite => Object.assign((fn: (version: number) => Promise<Board>, done?: string) => write(fn, done), { removal }), [write, removal]);
}

/** Follow, duplicate, delete and restore a board, with their toasts. */
export function useBoardActions() {
  const { boards } = useRepos();
  const toast = useToast();
  const navigate = useNavigate();
  const softDelete = useSoftDelete();
  const { me } = usePersona();
  const { nameOf } = usePeople();

  const toggleFollow = useCallback(
    async (b: Board) => {
      try {
        await (b.following ? boards.unfollow(b.id) : boards.follow(b.id));
        toast.show(b.following ? `Stopped following “${b.title}”` : `Following “${b.title}”: it is in your list and on Home`);
      } catch (e) {
        toast.error(e);
      }
    },
    [boards, toast],
  );

  const duplicate = useCallback(
    async (b: Board) => {
      try {
        const copy = await boards.duplicate(b.id);
        toast.show(`Duplicated as “${copy.title}” in My boards`);
        navigate(dataPaths.board(copy.id), { state: FOCUS_TITLE });
      } catch (e) {
        toast.error(e);
      }
    },
    [boards, navigate, toast],
  );

  const restore = useCallback(
    async (id: string, title: string) => {
      try {
        const b = await boards.restore(id);
        toast.show(`Board “${title}” restored`, { link: { label: 'Open it', to: dataPaths.board(b.id) } });
      } catch (e) {
        toast.error(e);
      }
    },
    [boards, toast],
  );

  /** Restores a page or a tile the person deleted, from Recently deleted. */
  const restorePart = useCallback(
    async (type: 'page' | 'widget_ref', board: string, id: string, name: string) => {
      try {
        await (type === 'page' ? boards.restorePage(board, id) : boards.restoreWidget(board, id));
        toast.show(`${type === 'page' ? 'Page' : 'Tile'} “${name}” restored`, { link: { label: 'Open the board', to: dataPaths.board(board) } });
      } catch (e) {
        toast.error(e);
      }
    },
    [boards, toast],
  );

  /** Resolves true when the board was deleted. */
  const remove = useCallback(
    async (b: Board) => {
      const rule = deleteRule(b, me?.id, nameOf(b.owner), nameOf(b.certifiedBy ?? b.owner));
      if (!rule.allowed) {
        toast.show(rule.reason, { tone: 'error' });
        return false;
      }
      const tiles = tileCount(b);
      return softDelete({
        confirm: {
          title: `Delete “${b.title}”?`,
          body: 'The figures themselves are not touched. You can undo this now, or restore it for 30 days from Recently deleted.',
          lost: [plural(b.pages.length, 'page'), plural(tiles, 'tile'), b.followers ? 'Its followers lose it from their list' : 'Nobody else follows it'],
          confirmLabel: 'Delete board',
        },
        remove: () => boards.remove(b.id, b.version),
        restore: () => boards.restore(b.id),
        done: `Board “${b.title}” deleted`,
      });
    },
    [boards, me, nameOf, softDelete, toast],
  );

  return { toggleFollow, duplicate, restore, restorePart, remove };
}

/**
 * Focus after a panel closes: a panel opened from a menu item (gone by then) would leave focus on the page body, so
 * it goes back to the last control focused outside any menu, panel or dialog: the button that opened the menu.
 */
export function useReturnFocus(): () => void {
  const last = useRef<HTMLElement | null>(null);
  useEffect(() => {
    const onFocus = (e: FocusEvent) => {
      const t = e.target;
      if (t instanceof HTMLElement && !t.closest('[role="menu"], [role="dialog"], [role="alertdialog"], .di-sheet')) last.current = t;
    };
    document.addEventListener('focusin', onFocus, true);
    return () => document.removeEventListener('focusin', onFocus, true);
  }, []);
  return useCallback(() => {
    window.setTimeout(() => {
      const a = document.activeElement;
      if ((!a || a === document.body) && last.current?.isConnected) last.current.focus();
    }, 60);
  }, []);
}
