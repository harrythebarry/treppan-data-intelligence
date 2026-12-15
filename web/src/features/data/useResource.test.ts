import { describe, expect, it } from 'vitest';
import { ResourceCache } from './useResource';

const deferred = <T>() => {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((a, b) => {
    resolve = a;
    reject = b;
  });
  return { promise, resolve, reject };
};

describe('the resource cache', () => {
  it('shares one request per key and keeps the answer', async () => {
    const cache = new ResourceCache();
    let calls = 0;
    const loader = async () => {
      calls += 1;
      return ['a'];
    };
    await Promise.all([cache.load('k', loader), cache.load('k', loader)]);
    expect(calls).toBe(1);
    expect(cache.get('k').data).toEqual(['a']);
    expect(cache.get('k').loading).toBe(false);
  });

  it('reuses an answer younger than maxAge and asks again when older', async () => {
    let t = 1_000;
    const cache = new ResourceCache(() => t);
    let calls = 0;
    const loader = async () => ++calls;
    await cache.load('k', loader, 5_000);
    await cache.load('k', loader, 5_000);
    expect(calls).toBe(1);
    t += 6_000;
    await cache.load('k', loader, 5_000);
    expect(calls).toBe(2);
  });

  it('keeps the previous data on screen while reloading, and records an error', async () => {
    const cache = new ResourceCache();
    await cache.load('k', async () => 1);
    const d = deferred<number>();
    const run = cache.load('k', () => d.promise);
    expect(cache.get('k')).toMatchObject({ data: 1, loading: true });
    d.reject(new Error('down'));
    await run;
    expect(cache.get('k')).toMatchObject({ data: 1, loading: false });
    expect((cache.get('k').error as Error).message).toBe('down');
  });

  it('shows an optimistic value at once and keeps what the write answers', async () => {
    const cache = new ResourceCache();
    await cache.load('k', async () => ({ n: 1 }));
    const d = deferred<{ n: number }>();
    const run = cache.mutate<{ n: number }>('k', (c) => ({ n: (c?.n ?? 0) + 1 }), () => d.promise);
    expect(cache.get('k').data).toEqual({ n: 2 });
    d.resolve({ n: 3 });
    await run;
    expect(cache.get('k').data).toEqual({ n: 3 });
  });

  it('rolls back a failed write and rethrows its error', async () => {
    const cache = new ResourceCache();
    await cache.load('k', async () => 'before');
    await expect(cache.mutate('k', 'after', async () => Promise.reject(new Error('refused')))).rejects.toThrow('refused');
    expect(cache.get('k').data).toBe('before');
  });

  it('drops an answer that arrives after a newer mutation', async () => {
    const cache = new ResourceCache();
    const d = deferred<string>();
    const run = cache.load('k', () => d.promise);
    await cache.mutate('k', 'mine');
    d.resolve('stale');
    await run;
    expect(cache.get('k').data).toBe('mine');
  });

  it('invalidates keys on screen by prefix and leaves others to reload when next shown', async () => {
    const cache = new ResourceCache();
    const counts: Record<string, number> = { 'lens:alerts': 0, 'lens:watches': 0, boards: 0 };
    const loader = (k: string) => async () => ++counts[k];
    for (const k of Object.keys(counts)) await cache.load(k, loader(k));
    const off = cache.subscribe('lens:alerts', () => undefined);
    cache.subscribe('boards', () => undefined);
    await cache.invalidate('lens:');
    expect(counts).toEqual({ 'lens:alerts': 2, 'lens:watches': 1, boards: 1 });
    expect(cache.get('lens:watches').at).toBe(0);
    off();
  });

  it('revalidates keys on screen when the window regains focus, throttled', async () => {
    let t = 10_000;
    const cache = new ResourceCache(() => t);
    const handlers: Record<string, () => void> = {};
    cache.attachFocus({ addEventListener: (type: string, fn: () => void) => void (handlers[type] = fn) } as unknown as Window);
    let calls = 0;
    await cache.load('k', async () => ++calls);
    cache.subscribe('k', () => undefined);
    handlers.focus();
    await Promise.resolve();
    expect(calls).toBe(1);
    t += 5_000;
    handlers.focus();
    await new Promise((r) => setTimeout(r, 0));
    expect(calls).toBe(2);
  });
});
