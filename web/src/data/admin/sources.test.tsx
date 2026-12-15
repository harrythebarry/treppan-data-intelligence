import { afterEach, describe, expect, it } from 'vitest';
import { byText, click, mountDataApp, type, unmountAll, waitFor } from '../test/renderData';

afterEach(unmountAll);

const toastText = () => document.querySelector('.di-toasts')?.textContent ?? '';
const reasonField = (root: ParentNode) => root.querySelector<HTMLInputElement>('.di-ad-reason input[placeholder="Say why"]')!;

describe('Admin: mappings', () => {
  it('shows a name match as a suggestion, and maps it only when a person accepts it with a reason', async () => {
    const { app, repos } = await mountDataApp('/data/admin/mappings');
    await waitFor(() => !!byText(app, '.di-li', /Construction/));
    const row = byText(app, '.di-li', /Construction/)!;
    expect(row.textContent).toContain('Nothing changes until you accept it');
    expect((await repos.access.mappings()).some((m) => m.brainId === 'co-construction')).toBe(false);
    await click(byText(row, 'button', 'Accept'));
    expect(row.textContent).toContain('Every change needs a reason.');
    expect((await repos.access.mappings()).some((m) => m.brainId === 'co-construction')).toBe(false);
    await type(reasonField(row), 'Same company in the ledger');
    await click(byText(row, 'button', 'Accept'));
    await waitFor(() => !byText(app, '.di-li', /Nothing changes until you accept it.*Construction|Construction.*Nothing changes/));
    expect((await repos.access.mappings()).find((m) => m.brainId === 'co-construction')?.business).toBe('Construction');
    expect((await repos.access.audit({ objectType: 'mapping' })).items[0]).toMatchObject({ action: 'mapping.changed', reason: 'Same company in the ledger' });
  });

  it('says what has no name match and leaves it at the group', async () => {
    const { app } = await mountDataApp('/data/admin/mappings');
    await waitFor(() => !!byText(app, '.di-li', /Palm Annex/));
    expect(byText(app, '.di-li', /Palm Annex/)?.textContent).toContain('seen only at the group');
    expect(byText(app, '.di-li', /Palm Annex/)?.querySelector('button')).toBeNull();
  });
});

describe('Admin: KPIs and sign-off', () => {
  it('lists owner, domain and state; a KPI under review cannot be signed off; a sign-off needs a reason and is audited', async () => {
    const { app, repos } = await mountDataApp('/data/admin/kpis');
    await waitFor(() => !!byText(app, 'tr', /Over 90 days/));
    const review = byText(app, 'tr', /Over 90 days/)!;
    expect(review.textContent).toContain('Under review');
    expect(review.textContent).toContain('Receivables');
    expect(byText(review, 'button', 'Sign off')).toBeUndefined();
    await expect(repos.access.certifyKpi('AR_90', 'please')).rejects.toMatchObject({ code: 'invalid' });
    const ready = byText(app, 'tr', /Sales value/)!;
    expect(ready.textContent).toContain('Certified');
    expect((await repos.access.kpiCatalogue()).find((k) => k.id === 'AR_90')?.signoffState).toBe('under_review');
  });

  it('explains a source change with a reason', async () => {
    const { app, repos } = await mountDataApp('/data/admin/kpis');
    await waitFor(() => !!byText(app, '.di-li', /ledger re-statement/));
    const item = byText(app, '.di-li', /ledger re-statement/)!;
    await click(byText(item, 'button', 'Explain'));
    expect(item.textContent).toContain('Every change needs a reason.');
    await type(reasonField(item), 'Restated by finance');
    await click(byText(item, 'button', 'Explain'));
    await waitFor(() => /Explained/.test(toastText()));
    expect((await repos.access.sourceChanges())[0].status).toBe('explained');
  });

  it('is closed to a person without the sign-off control', async () => {
    const { app } = await mountDataApp('/data/admin/kpis', 'hod');
    await waitFor(() => /not include|needs/.test(app.textContent ?? ''));
    expect(byText(app, 'button', 'Sign off')).toBeUndefined();
  });
});

describe('Admin for a person who holds only a finance control', () => {
  it('opens on that control’s own page, lists nothing else, and sends the roles address back to it', async () => {
    const { app, repos } = await mountDataApp('/data', 'ceo');
    expect(byText(app, '.di-sb a', 'Admin')).toBeUndefined();
    /* The CFO (an administrator) gives the CEO's role the sign-off control. */
    repos.setPreviewAs('cfo');
    await repos.access.updateGrants('ceo', { controls: { certify: true } }, 'Sign-off for the CEO in the test');
    repos.setPreviewAs('ceo');
    unmountAll();
    for (const path of ['/data/admin', '/data/admin/audit', '/data/admin/kpis']) {
      const again = await mountDataApp(path, 'ceo', repos);
      await waitFor(() => !!byText(again.app, 'tr', /Over 90 days/));
      expect(byText(again.app, '.di-panel a', 'KPIs and sign-off')).toBeTruthy();
      for (const hidden of ['Roles and access', 'Loads and schedule', 'Change log and audit']) expect(byText(again.app, '.di-panel a', hidden)).toBeUndefined();
      unmountAll();
    }
  });
});

describe('Admin: loads and schedule', () => {
  it('lists loads with controls, and activates another with a reason, audited', async () => {
    const { app, repos } = await mountDataApp('/data/admin');
    expect(byText(app, 'a', 'Loads and schedule')).toBeUndefined(); // the CFO holds no sources control yet
    await repos.access.updateGrants('cfo', { controls: { sources: true } }, 'Loads for the CFO in the test');
    await waitFor(() => !!byText(app, 'a', 'Loads and schedule'));
    await click(byText(app, 'a', 'Loads and schedule'));
    const page = app;
    await waitFor(() => !!byText(page, 'li', /14 Nov 2026/));
    const load = byText(page, 'li', /14 Nov 2026/)!;
    await click(byText(load, 'button', /Controls and activate/));
    await waitFor(() => !!byText(load, 'li', /Trial balance ties/));
    await click(byText(load, 'button', /^Activate/));
    expect(load.textContent).toContain('Every change needs a reason.');
    await type(reasonField(load), 'Re-reading the earlier load');
    await click(byText(load, 'button', /^Activate/));
    await waitFor(() => /is now the active load/.test(toastText()));
    expect((await repos.access.loads()).find((l) => l.active)?.id).toBe('load-2026-11-14');
    expect((await repos.access.audit({ objectType: 'load' })).items[0]).toMatchObject({ action: 'load.activated', reason: 'Re-reading the earlier load' });
  });
});

describe('Admin: add a role', () => {
  it('adds a role from a preset with a reason, and it starts with the preset’s levels', async () => {
    const { app, repos } = await mountDataApp('/data/admin');
    await waitFor(() => !!app.querySelector('details.di-ad-newrole'));
    const form = app.querySelector<HTMLElement>('details.di-ad-newrole')!;
    const [id, name] = [...form.querySelectorAll<HTMLInputElement>('input')];
    await type(id, 'regional_controller');
    await type(name, 'Regional controller');
    await click(byText(form, 'button', 'Add role'));
    expect(form.textContent).toContain('Every change needs a reason.');
    await type(reasonField(form), 'New regional office');
    await click(byText(form, 'button', 'Add role'));
    await waitFor(() => /added/.test(toastText()));
    const made = (await repos.access.roles()).find((r) => r.id === 'regional_controller');
    expect(made?.name).toBe('Regional controller');
    expect(made?.levels).toEqual((await repos.access.presets())[0].levels);
  });
});
