/** "Preview as" on a backend: the way back stays open, and a preview the server refuses is dropped. */
import { act } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { createHttpDataRepositories } from '../../features/data/http';
import { resourceCache } from '../../features/data/useResource';
import { DataContext } from '../context';
import { PreviewStrip } from '../layout/PreviewStrip';
import { mountNode, settle, unmountAll } from '../test/renderData';
import { PersonaProvider } from './PersonaProvider';
import { usePersona } from './usePersona';

const role = (id: string, admin: boolean) => ({ id, name: id, people: [], scope: 'group', levels: {}, parts: { admin }, certify: false, sources: false });
const person = { id: 'rania', name: 'Rania', initials: 'R', title: 'CFO', color: 'gray' };
const KEY = 'di-preview';

beforeEach(() => {
  localStorage.clear();
  resourceCache.clear();
});
afterEach(() => unmountAll());

function mount(refuse: string[] = []) {
  const asked: (string | null)[] = [];
  const repos = createHttpDataRepositories({
    fetcher: async (path, init) => {
      const as = (init?.headers as Record<string, string> | undefined)?.['X-Data-Preview-As'] ?? null;
      if (path.endsWith('/access/personas')) return new Response('[]', { status: 200 });
      asked.push(as);
      if (as && refuse.includes(as)) return new Response(JSON.stringify({ code: 'not_found' }), { status: 404 });
      const id = as ?? 'cfo';
      return new Response(JSON.stringify({ persona: id, person, role: role(id, id === 'cfo'), tracked: [], ownRole: 'cfo', previewing: as, previewCut: as === 'ceo' }), { status: 200 });
    },
  });
  let now: ReturnType<typeof usePersona> | undefined;
  function Probe() {
    now = usePersona();
    return null;
  }
  mountNode(
    <MemoryRouter>
      <DataContext.Provider value={{ repos, root: null }}>
        <PersonaProvider>
          <Probe />
          <PreviewStrip />
        </PersonaProvider>
      </DataContext.Provider>
    </MemoryRouter>,
  );
  return { asked, value: () => now as ReturnType<typeof usePersona> };
}

describe('Preview as, on a backend', () => {
  it('keeps the way back while previewing a role without Admin, and choosing the own role ends the preview', async () => {
    const { asked, value } = mount();
    await settle();
    expect(value().canPreview).toBe(true);
    await act(async () => value().setPersona('emp'));
    await settle();
    expect(asked.at(-1)).toBe('emp');
    expect(value().isAdmin).toBe(false);
    expect(value().canPreview).toBe(true);
    await act(async () => value().setPersona('cfo'));
    await act(async () => value().reloadAccess?.());
    await settle();
    expect(asked.at(-1)).toBeNull();
    expect(value().isAdmin).toBe(true);
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  it('says which role is previewed, says when something is left out, and ends the preview', async () => {
    const { value } = mount();
    const strip = () => document.querySelector('.di-preview');
    await settle();
    expect(strip()).toBeNull();
    await act(async () => value().setPersona('emp'));
    await settle();
    expect(strip()?.textContent).toContain('You are previewing as emp.');
    expect(strip()?.textContent).not.toContain('left out');
    await act(async () => value().setPersona('ceo'));
    await settle();
    expect(strip()?.textContent).toContain('Figures outside your own access are left out of this preview.');
    await act(async () => strip()?.querySelector('button')?.click());
    await settle();
    expect(strip()).toBeNull();
    expect(value().persona).toBe('cfo');
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  it('drops a kept preview the server refuses and reads the own access', async () => {
    localStorage.setItem(KEY, JSON.stringify({ user: '', persona: 'old_role' }));
    const { asked, value } = mount(['old_role']);
    await settle(20);
    expect(asked[0]).toBe('old_role');
    expect(asked.at(-1)).toBeNull();
    expect(value().persona).toBe('cfo');
    expect(localStorage.getItem(KEY)).toBeNull();
  });
});
