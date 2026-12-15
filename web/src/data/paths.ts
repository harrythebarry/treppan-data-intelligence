/**
 * Data Intelligence's addresses. Ids only, never a figure (architecture 3.2).
 *
 * Brain opens Data in a named tab (`brain-data`), so repeated clicks reuse one tab (design 5.2).
 */
import type { Id, ModuleId } from '../features/data/types';

export const DATA_BASE = '/data';
/** The window name Brain opens Data in. */
export const DATA_TAB = 'brain-data';

export const isDataPath = (pathname: string): boolean => pathname === DATA_BASE || pathname.startsWith(`${DATA_BASE}/`);

export const dataPaths = {
  home: DATA_BASE,
  ask: `${DATA_BASE}/ask`,
  boards: `${DATA_BASE}/boards`,
  templates: `${DATA_BASE}/boards/templates`,
  board: (id: Id) => `${DATA_BASE}/boards/${encodeURIComponent(id)}`,
  lens: `${DATA_BASE}/lens`,
  lenses: `${DATA_BASE}/lens/lenses`,
  alerts: `${DATA_BASE}/lens/alerts`,
  watches: `${DATA_BASE}/lens/watches`,
  signal: (id: Id) => `${DATA_BASE}/lens/${encodeURIComponent(id)}`,
  rooms: `${DATA_BASE}/rooms`,
  room: (id: Id) => `${DATA_BASE}/rooms/${encodeURIComponent(id)}`,
  evidence: `${DATA_BASE}/evidence`,
  tracked: `${DATA_BASE}/evidence/tracked`,
  playbooks: `${DATA_BASE}/evidence/playbooks`,
  evidenceCase: (id: Id) => `${DATA_BASE}/evidence/${encodeURIComponent(id)}`,
  /** A Brain task as the Data app shows it (KPI tag, evidence gate, comments): `/data/evidence/tasks/FIN-41`. */
  evidenceTask: (ref: Id) => `${DATA_BASE}/evidence/tasks/${encodeURIComponent(ref)}`,
  admin: `${DATA_BASE}/admin`,
  adminPeople: `${DATA_BASE}/admin/people`,
  adminWho: `${DATA_BASE}/admin/who`,
  adminDeleted: `${DATA_BASE}/admin/deleted`,
  adminAudit: `${DATA_BASE}/admin/audit`,
} as const;

export const MODULE_NAMES: Record<ModuleId | 'home', string> = {
  home: 'Home',
  boards: 'Databoards',
  lens: 'Data Lens',
  rooms: 'Datarooms',
  evidence: 'Evidence Intelligence',
  admin: 'Admin',
};

/** The module an address is in, from its first segment after /data. */
export function moduleOfPath(pathname: string): ModuleId | 'home' {
  const seg = pathname.slice(DATA_BASE.length).split('/').filter(Boolean)[0];
  return seg === 'boards' || seg === 'lens' || seg === 'rooms' || seg === 'evidence' || seg === 'admin' ? seg : 'home';
}

/**
 * Opens Data (or a page of it) in the `brain-data` tab, reusing it when it is already open.
 * `win` is the window to open from (a test passes a stand-in).
 */
export function openDataApp(path: string = DATA_BASE, win: Pick<Window, 'open'> | undefined = typeof window === 'undefined' ? undefined : window): void {
  if (!win) return;
  const target = isDataPath(path) ? path : DATA_BASE;
  const tab = win.open(target, DATA_TAB);
  tab?.focus?.();
}

/**
 * What the top bar's crumb and the document title name for an address: the module for the four modules, and the
 * finance screens' own names (they are not a module): Finance, Ask, Reports, Brief, and Admin for the sources pages.
 */
export function sectionOfPath(pathname: string): string {
  const seg = pathname.slice(DATA_BASE.length).split('/').filter(Boolean);
  switch (seg[0]) {
    case 'finance':
      return 'Finance';
    case 'ask':
      return 'Ask';
    case 'reports':
      return 'Reports';
    case 'brief':
      return 'Brief';
    default: {
      const mod = MODULE_NAMES[moduleOfPath(pathname)];
      return mod === 'Home' ? 'Today' : mod;
    }
  }
}

/** The finance pages that sit under `/data/admin` (they are the Settings group's, not the Admin module's). */
export const isFinanceAdminPath = (pathname: string): boolean => /^\/data\/admin\/(sources|integrations)(\/|$)/.test(pathname);
