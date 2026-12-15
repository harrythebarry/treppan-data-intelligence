import type { KeyboardEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import type { Id, Lens, Signal } from '../../features/data/types';
import { Tag } from '../common/Tag';
import { dataPaths } from '../paths';
import { day, SEVERITY, STATE, type SignalSort } from './signals';

type Col = { key: 'severity' | 'name' | 'since'; label: string; asc: SignalSort; desc: SignalSort };
const COLS: Col[] = [
  { key: 'severity', label: 'Severity', asc: 'severity_asc', desc: 'severity' },
  { key: 'name', label: 'Signal', asc: 'name', desc: 'name' },
  { key: 'since', label: 'Since', asc: 'oldest', desc: 'newest' },
];

/** The signals list: sortable by severity, headline and date; a row opens the signal (Enter or a click). */
export function SignalsTable({ rows, lenses, selected, sort, onSort, search, nameOf }: { rows: Signal[]; lenses: readonly Lens[]; selected?: Id; sort: SignalSort; onSort: (s: SignalSort) => void; search: string; nameOf: (id: Id) => string }) {
  const navigate = useNavigate();
  const open = (id: Id) => navigate(`${dataPaths.signal(id)}${search}`);
  const onKey = (e: KeyboardEvent, id: Id) => {
    if (e.key === 'Enter' && e.target === e.currentTarget) {
      e.preventDefault();
      open(id);
    }
  };
  const head = (c: Col) => {
    const on = sort === c.asc || sort === c.desc;
    const dir = on ? (sort === c.desc && c.asc !== c.desc ? 'descending' : 'ascending') : 'none';
    const next = on && sort === c.desc && c.asc !== c.desc ? c.asc : c.desc;
    return (
      <th key={c.key} aria-sort={dir}>
        <button type="button" className="di-sortbtn" onClick={() => onSort(next)}>
          {c.label}
          {on ? <span aria-hidden="true">{dir === 'descending' ? ' ▾' : ' ▴'}</span> : null}
        </button>
      </th>
    );
  };
  return (
    <div className="di-tw">
      <table className="di-table">
        <caption className="di-sr">Signals, sorted by {sort.replace('_', ' ')}</caption>
        <thead>
          <tr>
            {head(COLS[0])}
            {head(COLS[1])}
            <th>State</th>
            {head(COLS[2])}
            <th>Owner</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((s) => (
            <tr key={s.id} className={`click${s.id === selected ? ' sel' : ''}`} tabIndex={0} aria-selected={s.id === selected} onClick={() => open(s.id)} onKeyDown={(e) => onKey(e, s.id)}>
              <td>
                <span className="di-sev">
                  <i className={`di-sev-dot s${s.severity}`} aria-hidden="true" />
                  {SEVERITY[s.severity].label}
                </span>
              </td>
              <td>
                <Link to={`${dataPaths.signal(s.id)}${search}`} className="di-sig-link" onClick={(e) => e.stopPropagation()} tabIndex={-1}>
                  {s.headline}
                </Link>
                <div className="di-small di-muted">
                  {lenses.find((l) => l.id === s.lens)?.name ?? 'Lens removed'} · {s.slice}
                </div>
              </td>
              <td>
                <Tag tone={STATE[s.state].tone}>{STATE[s.state].label}</Tag>
              </td>
              <td className="di-nowrap">{day(s.since)}</td>
              <td className="di-nowrap">{nameOf(s.owner)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
