import { Link } from 'react-router-dom';
import type { Lens, LensSubscription, Signal, Widget } from '../../features/data/types';
import { Tag } from '../common/Tag';
import { dataPaths } from '../paths';
import { kindLabel, sliceLabel, STATUS } from './goal';
import { LensActionsBar } from './LensActionsBar';
import { LensKpi } from './LensKpi';
import { isOpen } from './signals';

/** A lens on the Lenses grid: its KPI with the lens drawn on it, then its name, objective, facts and actions. */
export function LensCard({ lens, signals, subs, widget, focused, onEdit, onGone }: { lens: Lens; signals: readonly Signal[]; subs: readonly LensSubscription[]; widget?: Widget; focused?: boolean; onEdit: (l: Lens) => void; onGone?: () => void }) {
  const open = signals.filter((s) => s.lens === lens.id && isOpen(s)).length;
  return (
    <article className={`di-card di-lcard${focused ? ' focus' : ''}`} id={`lens-${lens.id}`} aria-labelledby={`lens-${lens.id}-h`} tabIndex={focused ? -1 : undefined}>
      <LensKpi lens={lens} variant="card" />
      <div className="di-lcard-b">
        <div className="di-row between center tight">
          <h2 id={`lens-${lens.id}-h`} className="di-grow">
            {lens.name}
          </h2>
          <Tag tone={STATUS[lens.status].tone}>{STATUS[lens.status].label}</Tag>
        </div>
        <p className="di-small di-muted">{lens.objective}</p>
        <dl className="di-dl">
          <dt>Kind</dt>
          <dd>{kindLabel(lens.kind)}</dd>
          <dt>Slice</dt>
          <dd>{sliceLabel(lens.slice)}</dd>
          <dt>Owner</dt>
          <dd>{lens.owner}</dd>
          <dt>Signals</dt>
          <dd>{open ? <Link to={`${dataPaths.lens}?lens=${encodeURIComponent(lens.id)}`}>{open} open</Link> : 'None open'}</dd>
        </dl>
        <LensActionsBar lens={lens} signals={signals} subs={subs} widget={widget} onEdit={onEdit} onGone={onGone} />
      </div>
    </article>
  );
}
