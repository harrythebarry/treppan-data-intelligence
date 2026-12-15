import { useMemo, useState } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { createMockDataRepositories } from '../../features/data/mock';
import { DataContext } from '../context';
import { byText, click, mountNode, settle, unmountAll } from '../test/renderData';
import { ConfirmProvider } from './ConfirmDialog';
import { ToastProvider } from './Toaster';
import { useSoftDelete } from './useSoftDelete';

afterEach(unmountAll);

function Harness({ repos }: { repos: ReturnType<typeof createMockDataRepositories> }) {
  const softDelete = useSoftDelete();
  const [done, setDone] = useState<string>('');
  return (
    <button
      type="button"
      id="go"
      onClick={async () => {
        const a = (await repos.lens.alerts())[0];
        const ok = await softDelete({
          confirm: { title: 'Delete this alert?', body: 'You will no longer be told.', lost: ['The condition and who else is told'], confirmLabel: 'Delete alert' },
          remove: () => repos.lens.removeAlert(a.id, a.version),
          restore: () => repos.lens.restoreAlert(a.id),
          done: 'Alert deleted',
        });
        setDone(String(ok));
      }}
    >
      Delete {done}
    </button>
  );
}

function Frame() {
  const repos = useMemo(() => createMockDataRepositories({ fresh: true, latency: 0 }), []);
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  return (
    <div className="di-app" ref={setRoot}>
      <DataContext.Provider value={{ repos, root }}>
        <ToastProvider>
          <ConfirmProvider>
            <Harness repos={repos} />
            <span id="count" />
          </ConfirmProvider>
        </ToastProvider>
      </DataContext.Provider>
      <output id="repos" data-ok="1" ref={(el) => {
          if (el) (el as unknown as { repos: unknown }).repos = repos;
        }} />
    </div>
  );
}

const reposOf = () => (document.getElementById('repos') as unknown as { repos: ReturnType<typeof createMockDataRepositories> }).repos;

describe('deleting with ConfirmDialog and Undo', () => {
  it('asks first and names what is lost; Cancel deletes nothing', async () => {
    mountNode(<Frame />);
    await click(document.getElementById('go'));
    const dialog = document.querySelector('[role="alertdialog"]')!;
    expect(dialog.querySelector('h2')?.textContent).toBe('Delete this alert?');
    expect(dialog.querySelector('[aria-label="What will be lost"]')?.textContent).toContain('The condition and who else is told');
    expect(document.activeElement?.textContent).toBe('Cancel');
    await click(byText(dialog, 'button', 'Cancel'));
    await settle();
    expect(document.getElementById('go')?.textContent).toBe('Delete false');
    expect(await reposOf().lens.alerts()).toHaveLength(1);
  });

  it('deletes on confirm, offers Undo for ten seconds, and Undo restores it', async () => {
    mountNode(<Frame />);
    await click(document.getElementById('go'));
    await click(byText(document.querySelector('[role="alertdialog"]')!, 'button', 'Delete alert'));
    await settle();
    expect(await reposOf().lens.alerts()).toHaveLength(0);
    const toast = document.querySelector('.di-toasts');
    expect(toast?.getAttribute('aria-live')).toBe('polite');
    expect(toast?.textContent).toContain('Alert deleted');
    await click(byText(toast!, 'button', 'Undo'));
    await settle();
    expect(await reposOf().lens.alerts()).toHaveLength(1);
  });
});
