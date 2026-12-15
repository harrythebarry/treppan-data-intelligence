/**
 * A small read cache for the Data app (architecture, section 3.1; decision 10.1: in-house, no new dependency).
 *
 * - **Cache by key.** Every screen that asks for the same key shares one entry and one request in flight.
 * - **`reload`** asks again; the old data stays on screen meanwhile (`loading` is true).
 * - **`mutate`** writes optimistically: the new value shows at once, the write runs, and a failure puts the
 *   previous value back and rethrows (the screen shows the reason).
 * - **Revalidates** keys on screen when the window regains focus, and on `revalidateAll()` (after any write the
 *   repositories report, and later on the `load:changed` live event).
 *
 * Keys name what is read, never a figure: `boards`, `board:recv`, `widget:w-dso:{"period":"Nov"}`.
 */
import { useCallback, useEffect, useLayoutEffect, useRef, useSyncExternalStore } from 'react';

export interface ResourceState<T> {
  data: T | undefined;
  error: unknown;
  /** A request for this key is in flight (data, if any, is the previous answer). */
  loading: boolean;
  /** When the data was last loaded (ms), 0 before the first answer. */
  at: number;
}

export interface Resource<T> extends ResourceState<T> {
  reload(): Promise<void>;
  /** Show `next` at once, run `write`, keep what it answers (if anything); roll back and rethrow on failure. */
  mutate(next: T | ((current: T | undefined) => T), write?: () => Promise<T | void>): Promise<void>;
}

type Entry = {
  state: ResourceState<unknown>;
  loader?: () => Promise<unknown>;
  inflight?: Promise<void>;
  /** Bumped by every load and mutation: an older answer arriving late is dropped. */
  ticket: number;
  subs: Set<() => void>;
};

/** A screen mounted again within this reuses the cached answer without asking (ms). */
export const DEFAULT_MAX_AGE = 30_000;

const EMPTY: ResourceState<never> = Object.freeze({ data: undefined, error: undefined, loading: false, at: 0 });

export class ResourceCache {
  private readonly entries = new Map<string, Entry>();
  /** Focus revalidation waits this long after the last load of a key. */
  focusThrottleMs = 2_000;
  private focusAttached = false;

  constructor(private readonly now: () => number = () => Date.now()) {}

  private entry(key: string): Entry {
    let e = this.entries.get(key);
    if (!e) {
      e = { state: EMPTY, ticket: 0, subs: new Set() };
      this.entries.set(key, e);
    }
    return e;
  }

  private set(key: string, patch: Partial<ResourceState<unknown>>): void {
    const e = this.entry(key);
    e.state = { ...e.state, ...patch };
    e.subs.forEach((s) => s());
  }

  get<T>(key: string): ResourceState<T> {
    return (this.entries.get(key)?.state ?? EMPTY) as ResourceState<T>;
  }

  subscribe(key: string, listener: () => void): () => void {
    const e = this.entry(key);
    e.subs.add(listener);
    return () => void e.subs.delete(listener);
  }

  /**
   * Loads a key (one request at a time). `maxAge` (ms) leaves alone a key answered more recently than that;
   * 0 always asks again.
   */
  load<T>(key: string, loader: () => Promise<T>, maxAge = 0): Promise<void> {
    const e = this.entry(key);
    e.loader = loader;
    if (e.inflight) return e.inflight;
    if (maxAge > 0 && e.state.at > 0 && this.now() - e.state.at < maxAge) return Promise.resolve();
    const ticket = ++e.ticket;
    this.set(key, { loading: true });
    const run = loader().then(
      (data) => {
        if (e.ticket === ticket) this.set(key, { data, error: undefined, loading: false, at: this.now() });
      },
      (error: unknown) => {
        if (e.ticket === ticket) this.set(key, { error, loading: false, at: this.now() });
      },
    );
    const settled: Promise<void> = run.finally(() => {
      if (e.inflight === settled) e.inflight = undefined;
    });
    e.inflight = settled;
    return settled;
  }

  async mutate<T>(key: string, next: T | ((current: T | undefined) => T), write?: () => Promise<T | void>): Promise<void> {
    const e = this.entry(key);
    const previous = e.state;
    const value = typeof next === 'function' ? (next as (c: T | undefined) => T)(previous.data as T | undefined) : next;
    e.ticket += 1;
    e.inflight = undefined;
    this.set(key, { data: value, error: undefined, loading: false });
    if (!write) return;
    const ticket = e.ticket;
    try {
      const answer = await write();
      if (answer !== undefined && e.ticket === ticket) this.set(key, { data: answer, at: this.now() });
    } catch (err) {
      if (e.ticket === ticket) {
        e.state = previous;
        e.subs.forEach((s) => s());
      }
      throw err;
    }
  }

  /** Reloads every key with a loader whose name starts with `prefix` (all keys without one). */
  invalidate(prefix = ''): Promise<void> {
    const runs: Promise<void>[] = [];
    this.entries.forEach((e, key) => {
      if (key.startsWith(prefix) && e.loader) {
        if (e.subs.size) runs.push(this.load(key, e.loader));
        else e.state = { ...e.state, at: 0 };
      }
    });
    return Promise.all(runs).then(() => undefined);
  }

  /** Keys on screen, reloaded unless they loaded within `focusThrottleMs`. */
  revalidateVisible(): Promise<void> {
    const runs: Promise<void>[] = [];
    const t = this.now();
    this.entries.forEach((e, key) => {
      if (e.subs.size && e.loader && t - e.state.at >= this.focusThrottleMs) runs.push(this.load(key, e.loader));
    });
    return Promise.all(runs).then(() => undefined);
  }

  /** Revalidates on focus and when the tab is shown again. Once per cache. */
  attachFocus(target: Pick<Window, 'addEventListener'> | undefined = typeof window === 'undefined' ? undefined : window): void {
    if (this.focusAttached || !target) return;
    this.focusAttached = true;
    target.addEventListener('focus', () => void this.revalidateVisible());
    target.addEventListener('visibilitychange', () => {
      if (typeof document === 'undefined' || document.visibilityState === 'visible') void this.revalidateVisible();
    });
  }

  /** Tests only. */
  clear(): void {
    this.entries.clear();
  }
}

/** The Data app's one cache. */
export const resourceCache = new ResourceCache();

/** Reload keys starting with `prefix` that are on screen (others reload when next shown). */
export const invalidate = (prefix?: string): Promise<void> => resourceCache.invalidate(prefix);
/** Reload everything on screen: after a write, a preview change, or a new load. */
export const revalidateAll = (): Promise<void> => resourceCache.invalidate('');

/**
 * Read `key` with `load`, cached and shared. `key` null skips the read (a dependency is not ready).
 * The loader may change between renders; the latest one is used.
 */
export function useResource<T>(
  key: string | null,
  load: () => Promise<T>,
  opts: { revalidateOnFocus?: boolean; cache?: ResourceCache; /** Reuse an answer younger than this on mount (ms). */ maxAge?: number } = {},
): Resource<T> {
  const cache = opts.cache ?? resourceCache;
  const loader = useRef(load);
  /* The latest loader, kept before the read below runs (effects run in order). */
  useLayoutEffect(() => {
    loader.current = load;
  });

  const subscribe = useCallback((fn: () => void) => (key ? cache.subscribe(key, fn) : () => undefined), [cache, key]);
  const snapshot = useCallback(() => (key ? cache.get<T>(key) : (EMPTY as ResourceState<T>)), [cache, key]);
  const state = useSyncExternalStore(subscribe, snapshot, snapshot);

  useEffect(() => {
    if (!key) return;
    void cache.load(key, () => loader.current(), opts.maxAge ?? DEFAULT_MAX_AGE);
  }, [cache, key, opts.maxAge]);

  useEffect(() => {
    if (opts.revalidateOnFocus !== false) cache.attachFocus();
  }, [cache, opts.revalidateOnFocus]);

  const reload = useCallback(() => (key ? cache.load(key, () => loader.current()) : Promise.resolve()), [cache, key]);
  const mutate = useCallback(
    (next: T | ((current: T | undefined) => T), write?: () => Promise<T | void>) => (key ? cache.mutate<T>(key, next, write) : Promise.resolve()),
    [cache, key],
  );

  return { ...state, reload, mutate };
}
