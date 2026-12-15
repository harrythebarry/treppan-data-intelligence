import { act, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, describe, expect, it } from 'vitest';
import { ResourceCache, useResource } from './useResource';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const tick = () => act(async () => void (await new Promise((r) => setTimeout(r, 0))));
let cleanup: (() => void) | null = null;
afterEach(() => {
  cleanup?.();
  cleanup = null;
});

describe('useResource', () => {
  it('loads once for two components on one key, and rolls back a failed optimistic write', async () => {
    const cache = new ResourceCache();
    let calls = 0;
    const held: { api?: ReturnType<typeof useResource<string[]>> } = {};
    const load = async () => {
      calls += 1;
      return ['a'];
    };
    function A() {
      const r = useResource('list', load, { cache });
      useEffect(() => {
        held.api = r;
      });
      return <p id="a">{r.loading && !r.data ? 'loading' : (r.data ?? []).join(',')}</p>;
    }
    function B() {
      const r = useResource('list', load, { cache });
      return <p id="b">{(r.data ?? []).join(',')}</p>;
    }
    function Both() {
      const [, force] = useState(0);
      return (
        <div onClick={() => force((n) => n + 1)}>
          <A />
          <B />
        </div>
      );
    }
    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);
    cleanup = () => {
      act(() => root.unmount());
      host.remove();
    };
    act(() => root.render(<Both />));
    await tick();
    expect(calls).toBe(1);
    expect(host.querySelector('#a')?.textContent).toBe('a');
    expect(host.querySelector('#b')?.textContent).toBe('a');

    let failure: unknown = null;
    await act(async () => {
      failure = await held.api!.mutate((cur) => [...(cur ?? []), 'b'], () => Promise.reject(new Error('refused'))).catch((e: unknown) => e);
    });
    expect((failure as Error).message).toBe('refused');
    await tick();
    expect(host.querySelector('#b')?.textContent).toBe('a');

    await act(async () => {
      await held.api!.mutate((cur) => [...(cur ?? []), 'c'], async () => ['a', 'c']);
    });
    expect(host.querySelector('#a')?.textContent).toBe('a,c');
  });
});
