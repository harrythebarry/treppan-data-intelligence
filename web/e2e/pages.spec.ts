import { mkdirSync } from 'node:fs';
import path from 'node:path';
import type { Page } from '@playwright/test';
import { output } from './support/lane';
import { DATA, expect, point, saw, test } from './support/test';

/* Every page at phone and desktop width, light and dark: nothing scrolls sideways, nothing is cut off or runs off the
   screen, every word is readable on what is behind it, and the console stays quiet (the `as` fixture checks that).
   A picture of each is kept in e2e/.output/pages/, to be looked at by a person. */

const VIEWS = ['overview', 'cash_flow', 'receivables', 'payables', 'profit_and_loss', 'cash_and_bank', 'projects', 'vat', 'close_and_controls'];
const PAGES: [name: string, address: string][] = [
  ['home', '/data/'],
  ['ask', '/data/ask?question=What%20is%20our%20cash%20balance%3F'],
  ['boards', '/data/boards'],
  ['templates', '/data/boards/templates'],
  ['signals', '/data/lens'],
  ['lenses', '/data/lens/lenses'],
  ['monday', '/data/lens/monday'],
  ['alerts', '/data/lens/alerts'],
  ['watches', '/data/lens/watches'],
  ['rooms', '/data/rooms'],
  ['evidence', '/data/evidence'],
  ['tracked', '/data/evidence/tracked'],
  ['playbooks', '/data/evidence/playbooks'],
  ...VIEWS.map((v): [string, string] => [`finance-${v}`, `/data/finance/${v}`]),
  ['studio', '/data/finance/studio'],
  ['studio-new', '/data/finance/studio/new'],
  ['reports', '/data/reports'],
  ['report-new', '/data/reports/new'],
  ['brief', '/data/brief'],
  ['admin-roles', '/data/admin'],
  ['admin-people', '/data/admin/people'],
  ['admin-who', '/data/admin/who'],
  ['admin-mappings', '/data/admin/mappings'],
  ['admin-kpis', '/data/admin/kpis'],
  ['admin-deleted', '/data/admin/deleted'],
  ['admin-audit', '/data/admin/audit'],
  ['admin-sources', '/data/admin/sources'],
  ['admin-integrations', '/data/admin/integrations'],
];

for (const theme of ['light', 'dark'] as const) {
  for (const width of [390, 1440]) {
    test(`Every page at ${width} px, ${theme}`, point(`Pages ${width} ${theme}`), async ({ as, api }, info) => {
      test.setTimeout(600_000);
      const folder = path.join(output, 'pages', `${width}-${theme}`);
      mkdirSync(folder, { recursive: true });
      const cfo = await api('rania');
      const first = async (list: string) => (await cfo.get<{ items?: { id: string }[] }>(`${DATA}/${list}`)).body.items?.[0]?.id;
      const one: [string, string, string][] = [['board', 'boards?limit=1', '/data/boards/'], ['signal', 'signals?limit=1', '/data/lens/'], ['room', 'rooms?limit=1', '/data/rooms/'], ['case', 'cases?queue=all&limit=1', '/data/evidence/'], ['task', 'tracked-tasks?limit=1', '/data/evidence/tasks/']];
      const pages = [...PAGES];
      for (const [name, list, base] of one) {
        const id = await first(list);
        if (id) pages.push([name, `${base}${id}`]);
      }
      const page = await as('rania', { width, theme });
      const wrong: string[] = [];
      for (const [name, address] of pages) {
        await settled(page, address);
        for (const fault of await page.evaluate(faultsOf)) wrong.push(`${name}: ${fault}`);
        await picture(page, path.join(folder, `${name}.png`));
      }
      const loads = await as('omar', { width, theme });
      await settled(loads, '/data/admin/loads');
      for (const fault of await loads.evaluate(faultsOf)) wrong.push(`admin-loads: ${fault}`);
      await picture(loads, path.join(folder, 'admin-loads.png'));
      const admin = await as('nadia', { width, theme });
      await settled(admin, '/data/admin/people');
      await admin.getByRole('combobox', { name: 'Person' }).selectOption('rania');
      await admin.getByRole('button', { name: /^Preview as/ }).click();
      await expect(admin.getByRole('complementary', { name: 'Preview' })).toContainText('left out');
      await settled(admin, '/data/');
      for (const fault of await admin.evaluate(faultsOf)) wrong.push(`preview: ${fault}`);
      await picture(admin, path.join(folder, 'preview.png'));
      expect.soft(wrong.join('\n')).toBe('');
      saw(info, `${pages.length + 2} pages: no sideways scroll, nothing cut off, text contrast at least 4.5 (3 for large text), nothing in the console`);
    });
  }
}

async function settled(page: Page, address: string): Promise<void> {
  await page.goto(address);
  await expect(page.locator('main').first()).toBeVisible();
  await page.waitForLoadState('networkidle', { timeout: 10_000 }).catch(() => undefined); /* a followed room stays connected */
  await expect(page.locator('[aria-busy="true"], .di-skel')).toHaveCount(0);
  await page.waitForTimeout(900); /* figures count up */
}

/** The whole page: its parts scroll inside the frame, so the window is made as tall as what they hold. */
async function picture(page: Page, file: string): Promise<void> {
  const size = page.viewportSize()!;
  const hidden = await page.evaluate(() => Math.max(0, ...[...document.querySelectorAll('.di-app,.di-main,.di-body,.di-shell')].map((e) => (/auto|scroll/.test(getComputedStyle(e).overflowY) ? e.scrollHeight - e.clientHeight : 0))));
  await page.setViewportSize({ width: size.width, height: Math.min(size.height + hidden, 6_000) });
  await page.waitForTimeout(150);
  await page.screenshot({ path: file });
  await page.setViewportSize(size);
}

/** Runs in the page. */
function faultsOf(): string[] {
  const out = new Set<string>();
  const name = (e: Element) => `${e.tagName.toLowerCase()}${e.className && typeof e.className === 'string' ? `.${e.className.trim().split(/\s+/).slice(0, 2).join('.')}` : ''} "${(e.textContent ?? '').trim().replace(/\s+/g, ' ').slice(0, 50)}"`;
  const wide = document.documentElement.scrollWidth - innerWidth;
  if (wide > 0) out.add(`the page scrolls sideways by ${wide} px`);
  const pen = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!;
  const rgba = (colour: string): number[] => {
    pen.clearRect(0, 0, 1, 1);
    pen.fillStyle = colour;
    pen.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = pen.getImageData(0, 0, 1, 1).data as unknown as number[];
    return [r!, g!, b!, a! / 255];
  };
  const over = (top: number[], under: number[]) => [0, 1, 2].map((i) => top[i]! * top[3]! + under[i]! * (1 - top[3]!)).concat(1);
  const light = (c: number[]) => {
    const [r, g, b] = c.slice(0, 3).map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
  };
  const behind = (e: Element): number[] | null => {
    const layers: number[][] = [];
    for (let x: Element | null = e; x; x = x.parentElement) {
      const s = getComputedStyle(x);
      if (s.backgroundImage !== 'none') return null;
      const c = rgba(s.backgroundColor);
      if (c[3]! > 0) layers.push(c);
      if (c[3]! >= 0.999) break;
    }
    return layers.reverse().reduce((under, top) => over(top, under), [255, 255, 255, 1]);
  };
  const scrolls = (e: Element) => {
    for (let x: Element | null = e; x; x = x.parentElement) if (/auto|scroll/.test(getComputedStyle(x).overflowX) && x.scrollWidth > x.clientWidth) return true;
    return false;
  };
  const down = (e: Element) => {
    for (let x: Element | null = e; x; x = x.parentElement) if (/auto|scroll/.test(getComputedStyle(x).overflowY) && x.scrollHeight > x.clientHeight + 1) return true;
    return document.documentElement.scrollHeight > innerHeight;
  };
  for (const e of document.querySelectorAll('button,a,input,select,textarea')) {
    const box = e.getBoundingClientRect();
    if (box.height > 2 && e.checkVisibility() && box.bottom > innerHeight + 1 && !down(e)) out.add(`cannot be reached, below the screen: ${name(e)}`);
  }
  for (const e of document.querySelectorAll('svg[role="img"] text')) {
    const box = e.getBoundingClientRect();
    const edge = e.closest('svg')!.getBoundingClientRect();
    if (box.width > 2 && (box.left < edge.left - 1 || box.right > edge.right + 1)) out.add(`cut off in a chart: ${name(e)}`);
  }
  const words = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set<Element>();
  while (words.nextNode()) {
    const e = words.currentNode.parentElement;
    if (!e || seen.has(e) || !words.currentNode.textContent?.trim()) continue;
    seen.add(e);
    if (e.closest('script,style,option,.di-sr,.sr-only,[hidden],[aria-hidden="true"]')) continue;
    const style = getComputedStyle(e);
    const range = document.createRange();
    range.selectNodeContents(words.currentNode);
    const box = range.getBoundingClientRect();
    if (box.width < 2 || box.height < 2 || style.visibility === 'hidden' || !e.checkVisibility({ opacityProperty: true })) continue;
    if ((box.right > innerWidth + 1 || box.left < -1) && !scrolls(e)) out.add(`runs off the screen: ${name(e)}`);
    for (let x: Element | null = e, depth = 0; x && depth < 8; x = x.parentElement, depth += 1) {
      const s = getComputedStyle(x);
      if (!/hidden|clip/.test(s.overflowX) || s.textOverflow === 'ellipsis' || s.position === 'absolute') continue;
      const edge = x.getBoundingClientRect();
      if (box.right > edge.right + 1.5 && !scrolls(e)) out.add(`cut off: ${name(e)}`);
    }
    if (e.closest(':disabled,[aria-disabled="true"],.dis')) continue;
    const back = behind(e);
    if (!back) continue;
    const svg = e instanceof SVGElement;
    const front = over(rgba(svg ? style.fill : style.color), back);
    const [a, b] = [light(front), light(back)].sort((p, q) => q - p);
    const ratio = (a! + 0.05) / (b! + 0.05);
    const size = parseFloat(style.fontSize);
    const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
    if (/\b(undefined|NaN|\[object Object\])/.test(words.currentNode.textContent)) out.add(`a missing value: ${name(e)}`);
    if (ratio < (large ? 3 : 4.5)) out.add(`contrast ${ratio.toFixed(1)}: ${name(e)}`);
  }
  return [...out].slice(0, 12);
}
