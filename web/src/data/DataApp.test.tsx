import { afterEach, describe, expect, it } from 'vitest';
import { byText, click, mountDataApp, press, settle, unmountAll } from './test/renderData';

afterEach(unmountAll);

const sidebarLabels = (app: HTMLElement) => [...app.querySelectorAll('.di-sb .di-nv .di-lbl')].map((e) => e.textContent);

describe('the Data Intelligence app', () => {
  it('opens on Home for the CFO: greeting, the four modules, followed figures, what needs them, today’s items', async () => {
    const { app } = await mountDataApp('/data');
    expect(app.getAttribute('data-theme')).toBe('dark');
    expect(app.querySelector('h1')?.textContent).toMatch(/^Good (morning|afternoon|evening), Rania$/);
    expect([...app.querySelectorAll('.di-g-cards .di-card b')].map((b) => b.textContent)).toEqual(['Databoards', 'Data Lens', 'Datarooms', 'Evidence Intelligence']);
    expect(app.querySelectorAll('.di-wgrid .di-w').length).toBe(6);
    expect(app.querySelector('.di-wgrid .di-kv')?.textContent).toBe('AED 184.6M');
    expect(byText(app, 'td', /Approve October contractor invoices/)).toBeTruthy();
    expect(app.querySelectorAll('.di-list .di-li').length).toBeLessThanOrEqual(5);
    expect(document.title).toBe('Today · Data Intelligence');
  });

  it('draws the sidebar of Brain: Home, the modules with counts, Yours, Admin for the CFO, and Brain ↗', async () => {
    const { app } = await mountDataApp('/data');
    expect(sidebarLabels(app)).toEqual(['Home', 'Databoards', 'Data Lens', 'Datarooms', 'Evidence', 'My alerts', 'My watches', 'Finance views', 'Ask', 'Reports', 'Brief', 'Data and meaning', 'Integrations', 'Admin', 'Brain ↗']);
    const lens = byText(app, '.di-sb .di-nv', /Data Lens/);
    expect(lens?.getAttribute('aria-label')).toMatch(/^Data Lens, \d+ open signals$/);
    expect(app.querySelector('.di-sb a[href="/"]')).toBeTruthy();
  });

  it('collapses the sidebar to a rail from its button and from “[”, remembers it, and ignores “[” while typing', async () => {
    const { app } = await mountDataApp('/data');
    const toggle = () => app.querySelector<HTMLButtonElement>('.di-sb-toggle');
    expect(toggle()?.getAttribute('aria-label')).toBe('Collapse sidebar');
    expect(toggle()?.getAttribute('aria-expanded')).toBe('true');
    await click(toggle());
    expect(app.getAttribute('data-side')).toBe('min');
    expect(localStorage.getItem('di-side')).toBe('min');
    expect(toggle()?.getAttribute('aria-label')).toBe('Expand sidebar');
    expect(toggle()?.getAttribute('aria-expanded')).toBe('false');
    /* Every item keeps its name for screen readers and a tooltip. */
    for (const a of app.querySelectorAll('.di-sb .di-nv')) {
      expect(a.getAttribute('aria-label')).toBeTruthy();
      expect(a.getAttribute('title')).toBeTruthy();
    }
    await press('[');
    expect(app.getAttribute('data-side')).toBe('full');
    expect(localStorage.getItem('di-side')).toBe('full');
    const search = app.querySelector<HTMLInputElement>('.di-search input')!;
    search.focus();
    await press('[', search);
    expect(app.getAttribute('data-side')).toBe('full');
  });

  it('starts collapsed when it was left collapsed', async () => {
    localStorage.setItem('di-side', 'min');
    const { app } = await mountDataApp('/data');
    expect(app.getAttribute('data-side')).toBe('min');
  });

  it('switches theme and remembers it', async () => {
    const { app } = await mountDataApp('/data');
    await click(app.querySelector('[aria-label="Light theme"]'));
    expect(app.getAttribute('data-theme')).toBe('light');
    expect(localStorage.getItem('di-theme')).toBe('light');
    expect(app.querySelector('[aria-label="Light theme"]')?.getAttribute('aria-pressed')).toBe('true');
  });

  it('previews as a team member: finance figures lock, modules they lack leave the sidebar, and their tracked figure shows', async () => {
    const { app } = await mountDataApp('/data');
    await click(app.querySelector('.di-top .di-avatar'));
    await click(byText(document.body, '[role="menuitemradio"]', /Yousef Saleh/));
    await settle();
    expect(sidebarLabels(app)).toEqual(['Home', 'Databoards', 'My alerts', 'My watches', 'Finance views', 'Ask', 'Reports', 'Brief', 'Brain ↗']);
    expect(app.querySelector('h1')?.textContent).toMatch(/Yousef$/);
    const titles = [...app.querySelectorAll('.di-wgrid .di-w h2')].map((h) => h.textContent);
    expect(titles).toContain('Budget used, Tréppan Serenique');
    expect(app.querySelector('.di-wgrid')?.textContent).not.toContain('AED 184.6M');
  });

  it('shows a module the persona lacks as an access message, and keeps My alerts open', async () => {
    const lens = await mountDataApp('/data/lens', 'emp');
    expect(lens.app.textContent).toContain('Your role does not include Data Lens.');
    unmountAll();
    const alerts = await mountDataApp('/data/lens/alerts', 'emp');
    expect(alerts.app.querySelector('h1')?.textContent).toBe('My alerts');
  });

  it('renders each module’s placeholder at its routes, and sends an unknown address Home', async () => {
    /* Databoards, Datarooms, Evidence and Admin are built (their routes are tested in their own folders). */
    for (const [path, label] of [
      ['/data/evidence/playbooks', 'Evidence playbooks'],
      ['/data/admin/roles', 'Roles and access'],
    ]) {
      const { app } = await mountDataApp(path);
      expect(app.querySelector('h1')?.textContent, path).toBe(label);
      unmountAll();
    }
    const { app } = await mountDataApp('/data/nowhere');
    expect(app.querySelector('h1')?.textContent).toMatch(/^Good/);
  });

  it('offers the widget menu on every figure, Export only with export access', async () => {
    const cfo = await mountDataApp('/data', 'cfo');
    await click(cfo.app.querySelector('[aria-label="More options for Free cash"]'));
    const items = [...document.querySelectorAll('[role="menu"] [role="menuitem"]')].map((b) => b.firstChild?.textContent);
    expect(items).toEqual(['Add to a dashboard…', 'Set an alert…', 'Watch with a lens…', 'Watch conversations…', 'Evidence', 'Ask about this', 'Open a Dataroom', 'Raise task', 'Export data']);
    unmountAll();
    const ceo = await mountDataApp('/data', 'ceo');
    await click(ceo.app.querySelector('[aria-label="More options for Free cash"]'));
    const exp = byText(document.body, '[role="menuitem"]', /^Export data/);
    expect(exp?.getAttribute('aria-disabled')).toBe('true');
    expect(exp?.textContent).toContain('needs Export access');
  });
});
