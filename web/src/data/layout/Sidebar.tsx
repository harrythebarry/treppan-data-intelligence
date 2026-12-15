import { Aperture, Bell, ChartColumnBig, ExternalLink, Eye, House, MessagesSquare, PanelLeftClose, PanelLeftOpen, ShieldCheck, SlidersHorizontal } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';
import type { ModuleId } from '../../features/data/types';
import { useRepos } from '../context';
import { DATA_BASE, dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource } from '../useData';
import type { SideState } from './prefs';
import { PreviewAs } from './PreviewAs';

/** `countLabel`: what the count counts, singular and plural ("open signal", "open signals"). */
type Item = { to: string; label: string; icon: ReactNode; count?: number; hot?: boolean; countLabel?: [string, string]; on: boolean };

function NavItem({ item }: { item: Item }) {
  const n = item.count ?? 0;
  const name = n && item.countLabel ? `${item.label}, ${n} ${item.countLabel[n === 1 ? 0 : 1]}` : item.label;
  return (
    <Link to={item.to} className={`di-nv${item.on ? ' on' : ''}`} aria-current={item.on ? 'page' : undefined} aria-label={name} title={name}>
      {item.icon}
      <span className="di-lbl">{item.label}</span>
      {n ? (
        <span className={`di-cnt${item.hot ? ' hot' : ''}`} aria-hidden="true">
          {n}
        </span>
      ) : null}
    </Link>
  );
}

/**
 * The Data sidebar, in Brain's design: brand and collapse toggle, Home, the four modules (with what waits), Yours
 * (My alerts, My watches), Settings (Admin, for data administrators), Brain ↗, and the me-card ("Preview as").
 * Collapsed (`side` "min", toggled by the button or "["), it is a rail of icons; every item keeps its name.
 */
export function Sidebar({ side, onToggle }: { side: SideState; onToggle: () => void }) {
  const repos = useRepos();
  const { pathname } = useLocation();
  const { mayUse, isAdmin, me, access } = usePersona();
  const summary = useDataResource('home:summary', () => repos.home.summary());
  const s = summary.data;
  const rest = pathname.slice(DATA_BASE.length).split('/').filter(Boolean);
  const personal = rest[0] === 'lens' && (rest[1] === 'alerts' || rest[1] === 'watches');
  const inModule = (m: ModuleId) => rest[0] === m && !personal;
  const modules: (Item & { module: ModuleId })[] = [
    { module: 'boards', to: dataPaths.boards, label: 'Databoards', icon: (<ChartColumnBig size={17} aria-hidden="true" />), count: s?.modules.boards.count, countLabel: ['followed', 'followed'], on: inModule('boards') },
    { module: 'lens', to: dataPaths.lens, label: 'Data Lens', icon: (<Aperture size={17} aria-hidden="true" />), count: s?.modules.lens.count, countLabel: ['open signal', 'open signals'], hot: true, on: inModule('lens') },
    { module: 'rooms', to: dataPaths.rooms, label: 'Datarooms', icon: (<MessagesSquare size={17} aria-hidden="true" />), count: s?.modules.rooms.count, countLabel: ['open room', 'open rooms'], on: inModule('rooms') },
    { module: 'evidence', to: dataPaths.evidence, label: 'Evidence', icon: (<ShieldCheck size={17} aria-hidden="true" />), count: s?.modules.evidence.count, countLabel: ['to review', 'to review'], hot: true, on: inModule('evidence') },
  ];
  const full = side === 'full';
  return (
    <nav className="di-sb" aria-label="Data Intelligence">
      <div className="di-sb-brand">
        <span className="di-mark" aria-hidden="true">
          F
        </span>
        <b>Fakhruddin Data</b>
        <button type="button" className="di-sb-toggle" onClick={onToggle} aria-label={full ? 'Collapse sidebar' : 'Expand sidebar'} aria-expanded={full} title={`${full ? 'Collapse' : 'Expand'} sidebar ( [ )`}>
          {full ? <PanelLeftClose size={16} aria-hidden="true" /> : <PanelLeftOpen size={16} aria-hidden="true" />}
        </button>
      </div>
      <NavItem item={{ to: dataPaths.home, label: 'Home', icon: <House size={17} aria-hidden="true" />, on: rest.length === 0 }} />
      <div className="di-sec" role="presentation">
        Modules
      </div>
      {modules
        .filter((m) => mayUse(m.module))
        .map((m) => (
          <NavItem key={m.module} item={m} />
        ))}
      <div className="di-sec" role="presentation">
        Yours
      </div>
      <NavItem item={{ to: dataPaths.alerts, label: 'My alerts', icon: <Bell size={17} aria-hidden="true" />, count: s?.alerts, countLabel: ['alert', 'alerts'], on: personal && rest[1] === 'alerts' }} />
      <NavItem item={{ to: dataPaths.watches, label: 'My watches', icon: <Eye size={17} aria-hidden="true" />, count: s?.watches, countLabel: ['watch', 'watches'], on: personal && rest[1] === 'watches' }} />
      {isAdmin ? (
        <>
          <div className="di-sec" role="presentation">
            Settings
          </div>
          <NavItem item={{ to: dataPaths.admin, label: 'Admin', icon: <SlidersHorizontal size={17} aria-hidden="true" />, on: inModule('admin') }} />
        </>
      ) : null}
      <span className="di-spacer" />
      {/* A full page load: Brain starts in a fresh document (LoginForm explains why). */}
      <a href="/" className="di-nv" aria-label="Brain, back to your work" title="Brain">
        <ExternalLink size={17} aria-hidden="true" />
        <span className="di-lbl">Brain ↗</span>
      </a>
      <PreviewAs
        side="top"
        align="start"
        trigger={
          <button type="button" className="di-me" aria-label={me ? `Account and preview as: ${me.name}` : 'Account'} title={me?.name}>
            <span className="di-av" aria-hidden="true">
              {me?.initials ?? '··'}
            </span>
            <span className="di-me-t">
              <b>{me?.name ?? 'Loading…'}</b>
              <small>{access ? `${access.role.name} · Preview as` : ''}</small>
            </span>
          </button>
        }
      />
    </nav>
  );
}
