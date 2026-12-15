import { describe, expect, it } from 'vitest';
import type { Board, Kpi, Template, Widget, WidgetData } from '../../features/data/types';
import { asTable, canEditBoard, canTransferBoard, currentPage, deleteRule, describeFilters, filtersFor, groupBoards, joinExports, pageDeleteReason, plural, sectionEmpty, shareSearch, slicersFromParams, templateFacts, tileCount, titleError, transferChoices, withSlicer } from './boardRules';

const board = (b: Partial<Board>): Board => ({
  id: 'b',
  title: 'Board',
  owner: 'rania',
  scope: 'group',
  certified: false,
  defaultPage: 0,
  pages: [{ id: 'p1', name: 'Overview', filters: {}, widgets: [] }],
  followers: 0,
  following: false,
  createdBy: 'rania',
  createdAt: '',
  updatedAt: '',
  version: 1,
  ...b,
});

describe('the Databoards rules', () => {
  it('groups boards into Following, My boards, Department and Group, each board once', () => {
    const g = groupBoards(
      [board({ id: 'f', following: true, owner: 'rania' }), board({ id: 'm', owner: 'rania', scope: 'mine' }), board({ id: 'd', owner: 'karim', scope: 'department' }), board({ id: 'g', owner: 'omar' }), board({ id: 'c', owner: 'omar', scope: 'company' })],
      'rania',
    );
    expect(Object.fromEntries(Object.entries(g).map(([k, v]: [string, Board[]]) => [k, v.map((b) => b.id)]))).toEqual({ following: ['f'], mine: ['m'], department: ['d'], group: ['g', 'c'], finance: [] });
  });

  it('lets only the owner change a board (an administrator transfers it instead), locked or not', () => {
    expect(canEditBoard({ owner: 'rania' }, 'rania')).toBe(true);
    expect(canEditBoard({ owner: 'omar' }, 'rania')).toBe(false);
    expect(canEditBoard({ owner: 'karim' }, 'rania')).toBe(false);
    expect(canEditBoard({ owner: 'omar' }, undefined)).toBe(false);
    expect(canTransferBoard({ owner: 'omar' }, 'rania', true)).toBe(true);
    expect(canTransferBoard({ owner: 'omar' }, 'yusuf', false)).toBe(false);
    expect(canTransferBoard({ owner: 'yusuf' }, 'yusuf', false)).toBe(true);
  });

  it('never offers an administrator a board they do not own as a transfer to themselves', () => {
    const people = [{ id: 'rania' }, { id: 'omar' }, { id: 'hana' }];
    expect(transferChoices(people, { owner: 'omar' }, 'rania').map((p) => p.id)).toEqual(['hana']);
    expect(transferChoices(people, { owner: 'rania' }, 'rania').map((p) => p.id)).toEqual(['omar', 'hana']);
  });

  it('lets only the owner delete, and a certified board only its certifying owner, even after a transfer', () => {
    expect(deleteRule({ owner: 'rania', certified: true, certifiedBy: 'rania' }, 'rania', 'Rania Aziz')).toEqual({ allowed: true, reason: 'Restorable for 30 days' });
    expect(deleteRule({ owner: 'hana', certified: true, certifiedBy: 'hana' }, 'rania', 'Hana Qureshi')).toEqual({ allowed: false, reason: 'Certified: only its certifying owner, Hana Qureshi, can delete it' });
    /* Omar certified it, then it was transferred to Rania: owning it is not enough. */
    expect(deleteRule({ owner: 'rania', certified: true, certifiedBy: 'omar' }, 'rania', 'Rania Aziz', 'Omar Siddiqui')).toEqual({ allowed: false, reason: 'Certified: only its certifying owner, Omar Siddiqui, can delete it' });
    expect(deleteRule({ owner: 'rania', certified: false }, 'rania', 'Rania Aziz').allowed).toBe(true);
    expect(deleteRule({ owner: 'karim', certified: false }, 'rania', 'Karim Haddad').reason).toBe('Only its owner, Karim Haddad, can delete it');
  });

  it('says an empty section’s boards are under Following when the person follows them all', () => {
    const g = groupBoards([board({ id: 'pack', owner: 'omar', following: true }), board({ id: 'cash', owner: 'omar', following: true }), board({ id: 'w', owner: 'karim', scope: 'department' })], 'rania');
    expect(sectionEmpty('group', g, 'rania')).toBe('The company and group boards shared with you are all under Following.');
    expect(sectionEmpty('mine', g, 'rania')).toBe('Boards you make are yours until you publish them. Start one from a template, a sentence or a copy.');
    const one = groupBoards([board({ id: 'w', owner: 'karim', scope: 'department', following: true })], 'rania');
    expect(sectionEmpty('department', one, 'rania')).toBe('The department board shared with you is under Following.');
    expect(sectionEmpty('group', one, 'rania')).toBe('No company or group boards are shared with you.');
  });

  it('shares the open page and its slicers, never a passing selection or anything else', () => {
    expect(shareSearch(new URLSearchParams('page=recv-p3&company=Fakhruddin+Properties&cross=Tr%C3%A9ppan&x=1'))).toBe('page=recv-p3&company=Fakhruddin+Properties');
    expect(shareSearch(new URLSearchParams(''))).toBe('');
  });

  it('keeps the last page, and says why a page cannot be deleted', () => {
    expect(pageDeleteReason(board({}), true, null)).toBe('A board keeps at least one page');
    expect(pageDeleteReason(board({ pages: [...board({}).pages, { id: 'p2', name: 'Two', filters: {}, widgets: [] }] }), true, null)).toBeNull();
    expect(pageDeleteReason(board({}), false, 'Only its owner, Omar Siddiqui, can change it')).toBe('Only its owner, Omar Siddiqui, can change it');
  });

  it('requires a title and refuses a figure in it', () => {
    expect(titleError(' ')).toBe('Give the board a title.');
    expect(titleError('', 'page')).toBe('Give the page a name.');
    expect(titleError('Collections at 82%')).toBe('A title names people and directions, never a figure.');
    expect(titleError('Tréppan collections')).toBeNull();
  });

  it('opens the page in the address, else the default page', () => {
    const b = board({ defaultPage: 1, pages: [{ id: 'a', name: 'A', filters: {}, widgets: [] }, { id: 'b', name: 'B', filters: {}, widgets: [] }] });
    expect(currentPage(b, null).page.id).toBe('b');
    expect(currentPage(b, 'a')).toMatchObject({ index: 0, page: { id: 'a' } });
    expect(currentPage(b, 'gone').page.id).toBe('b');
  });

  it('reads the slicers from the address and clears a project outside a newly chosen company', () => {
    const params = new URLSearchParams('page=p1&period=Oct&project=Tr%C3%A9ppan%20Tower&compare=last_year&compare2=x');
    expect(slicersFromParams(params)).toEqual({ period: 'Oct', project: 'Tréppan Tower', compare: 'last_year' });
    const projects = [
      { name: 'Tréppan Tower', company: 'Tréppan Developments' },
      { name: 'Maimoon Gardens', company: 'Fakhruddin Properties' },
    ];
    expect(withSlicer(params, 'company', 'Fakhruddin Properties', projects).get('project')).toBeNull();
    expect(withSlicer(params, 'company', 'Tréppan Developments', projects).get('project')).toBe('Tréppan Tower');
    expect(withSlicer(params, 'period', '', projects).has('period')).toBe(false);
  });

  it('draws a tile with its own filters when it keeps them, else the page’s and the selection', () => {
    expect(filtersFor({}, { period: 'Oct' }, 'Tréppan Tower')).toEqual({ period: 'Oct', cross: 'Tréppan Tower' });
    expect(filtersFor({ ownFilters: { project: 'Maimoon Gardens' } }, { period: 'Oct' }, 'Tréppan Tower')).toEqual({ project: 'Maimoon Gardens' });
  });

  it('describes the filters in force in words', () => {
    const rows = describeFilters({ company: 'Tréppan Developments', compare: 'last_year' }, 'Tréppan Tower', [{ id: 'Nov', label: 'November 2026' }]);
    expect(rows.map((r) => `${r.name}: ${r.value}`)).toEqual(['Period: November 2026', 'Company: Tréppan Developments', 'Project: Tréppan Tower (selected on a chart)', 'Compare with: The same month last year']);
  });

  it('says a template’s owner, whether every tile is certified, and how many stay locked', () => {
    const w = (id: string, kpi: string, route: Widget['route'] = 'certified'): Widget => ({ id, kpi, type: 'kpi', title: id, request: { kpi }, route, domain: 'cash' });
    const k = (id: string, owner: string, cert: Kpi['cert'] = 'certified'): Kpi => ({ id, owner, cert, label: id, domain: 'cash', unit: 'aed', up: true });
    const t: Template = { id: 't', title: 'T', question: 'Q', widgets: ['a', 'b', 'c'] };
    const facts = templateFacts(t, [w('a', 'A'), w('b', 'B'), w('c', 'A')], [k('A', 'Treasury'), k('B', 'Receivables', 'review')], (x) => x.kpi === 'A');
    expect(facts).toEqual({ tiles: 3, owner: 'Treasury', certified: false, locked: 1 });
    expect(templateFacts({ ...t, widgets: ['a'] }, [w('a', 'A')], [k('A', 'Treasury')], () => true).certified).toBe(true);
    expect(templateFacts({ ...t, widgets: ['a'] }, [w('a', 'A', 'composed')], [k('A', 'Treasury')], () => true).certified).toBe(false);
  });

  it('draws every kind of widget data as a table, numbers kept as numbers', () => {
    const load = { id: 'l', at: '', label: '', stale: false };
    const cases: [WidgetData, string[], unknown[]][] = [
      [{ kind: 'kpi', unit: 'pct', figure: { kpi: 'K', slice: 'Group', value: 82.5, prev: 86.1, target: 90, trend: [], load } }, ['Figure', 'Value'], [{ label: 'Now', value: 82.5 }, { label: 'Previous load', value: 86.1 }, { label: 'Target', value: 90 }]],
      [{ kind: 'bar', unit: 'pct', rows: [{ label: 'A', value: 1, compare: 2 }], selectable: true }, ['Name', 'Value', 'Last year'], [{ label: 'A', value: 1, compare: 2 }]],
      [{ kind: 'line', unit: 'pct', labels: ['Jun'], series: [{ name: 'Group', values: [91], tone: 'viz1' }] }, ['Month', 'Group'], [{ month: 'Jun', s0: 91 }]],
      [{ kind: 'columns', unit: 'count', labels: ['Current'], values: [18.4] }, ['Name', 'Value'], [{ label: 'Current', value: 18.4 }]],
      [{ kind: 'list', items: [{ name: 'E', state: 'Open', tone: 'gray' }], done: 0, total: 1 }, ['Name', 'State', 'Note'], [{ name: 'E', state: 'Open', note: null }]],
      [{ kind: 'checklist', items: [{ id: 'c1', area: 'VAT', title: 'Refile', owner: 'leena', due: '4 Dec', state: 'blocked' }] }, ['Item', 'Area', 'Due', 'State'], [{ id: 'c1', title: 'Refile', area: 'VAT', due: '4 Dec', state: 'blocked' }]],
    ];
    for (const [data, columns, rows] of cases) {
      const t = asTable(data);
      expect(t.columns.map((c) => c.label)).toEqual(columns);
      expect(t.rows).toEqual(rows);
    }
    const table: WidgetData = { kind: 'table', columns: [], rows: [], rowKey: 'x' };
    expect(asTable(table)).toBe(table);
  });

  it('joins a page’s exports under the board and page names, and counts in words', () => {
    expect(joinExports({ title: 'Cash' }, { name: 'Overview' }, [{ title: 'Free cash', content: '# Exported by X\nslice,value' }])).toBe('# Cash · Overview\n\n# Free cash\n# Exported by X\nslice,value');
    expect(plural(1, 'page')).toBe('1 page');
    expect(plural(3, 'tile')).toBe('3 tiles');
    expect(tileCount(board({ pages: [{ id: 'a', name: 'A', filters: {}, widgets: [{ id: 'r', widget: 'w', position: 0, size: 'kpi' }] }] }))).toBe(1);
  });
});
