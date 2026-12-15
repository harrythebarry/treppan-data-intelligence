import { useEffect, useRef, useState } from 'react';
import { isDataError } from '../../features/data/errors';
import { extendedRooms, type RoomEvent } from '../../features/data/http/rooms';
import { invalidate, resourceCache } from '../../features/data/useResource';
import { useRepos } from '../context';
import { usePersona } from '../persona/usePersona';

/**
 * Whether what others do here shows by itself: `live`, `waiting` (the feed dropped and is being opened again), or `off`
 * (the mocks, a preview, or a room that is not on screen).
 */
export type FeedState = 'off' | 'waiting' | 'live';

/** Seconds between tries after the feed drops: soon at first, then every half minute. */
const TRIES = [1, 2, 5, 10, 30];
const hidden = () => document.visibilityState === 'hidden';

/**
 * Keeps an open room up to date. The feed says only that the room changed; this reads the room again over the routes
 * that check who is asking, so the feed can never carry what a reader may not see. One stream per room on screen; it
 * closes while the tab is hidden.
 */
export function useRoomFeed(id: string | undefined): FeedState {
  const { rooms } = useRepos();
  const { persona, access } = usePersona();
  const previewing = !!access?.previewing;
  const [state, setState] = useState<FeedState>('off');
  const seen = useRef(0);
  const extended = extendedRooms(rooms);
  const on = !!id && !!extended && !previewing;

  useEffect(() => {
    if (!on || !id || !extended) return;
    const prefix = `${persona}|room:${id}`;
    let over = false;
    let stream: AbortController | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let wake: (() => void) | undefined;
    let reading = false;
    let again = false;
    seen.current = 0;

    /* A read already on its way may have been answered before the change, so it is followed by another. */
    const refresh = async () => {
      again = true;
      if (reading) return;
      reading = true;
      while (again && !over) {
        again = resourceCache.get(prefix).loading || resourceCache.get(`${prefix}:messages`).loading;
        await Promise.all([invalidate(prefix), invalidate(`${persona}|rooms:all`)]);
      }
      reading = false;
    };

    const take = (e: RoomEvent): boolean => {
      if (e.name === 'end') {
        if (e.reason === 'time' || e.reason === 'unavailable') return true;
        /* Removed, out of access, or deleted: reading the room again says which. */
        void refresh();
        return false;
      }
      setState('live');
      /* Also on opening: the page was read before the feed began, or before it dropped, and may have missed something. */
      if (e.seq !== seen.current) void refresh();
      seen.current = e.seq;
      return true;
    };

    const run = async () => {
      let tries = 0;
      while (!over) {
        if (hidden()) {
          setState('waiting');
          await new Promise<void>((done) => (wake = done));
          wake = undefined;
          continue;
        }
        stream = new AbortController();
        let pause = true;
        try {
          for await (const e of extended.events(id, stream.signal)) {
            if (over) return;
            tries = 0;
            if (!take(e)) return setState('off');
            if (e.name === 'end' && e.reason === 'time') pause = false;
          }
        } catch (e) {
          if (over) return;
          if (isDataError(e, 'forbidden') || isDataError(e, 'out_of_scope') || isDataError(e, 'not_found')) {
            void refresh();
            return setState('off');
          }
        }
        if (over) return;
        if (!pause) continue;
        setState('waiting');
        if (hidden()) continue;
        const wait = TRIES[Math.min(tries, TRIES.length - 1)] * 1_000;
        tries += 1;
        await new Promise<void>((done) => {
          wake = done;
          timer = setTimeout(done, wait);
        });
        wake = undefined;
      }
    };
    const onVisible = () => {
      if (hidden()) stream?.abort();
      else wake?.();
    };
    document.addEventListener('visibilitychange', onVisible);
    void run();
    return () => {
      over = true;
      document.removeEventListener('visibilitychange', onVisible);
      clearTimeout(timer);
      stream?.abort();
      wake?.();
      setState('off');
    };
  }, [on, id, extended, persona]);

  return on ? state : 'off';
}
