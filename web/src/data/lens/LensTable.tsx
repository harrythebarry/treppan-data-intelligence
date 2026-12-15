import type { Id, Kpi, Lens, LensSubscription, Signal, Widget } from '../../features/data/types';
import { Tag } from '../common/Tag';
import { usePersona } from '../persona/usePersona';
import { goalText, kindLabel, lensVerdict, STATUS, VERDICT } from './goal';
import { LensActionsBar } from './LensActionsBar';

/**
 * Lenses as a table. "Holds" here is the engine's verdict on the lens (no figure is read for a table row); the goal's
 * number shows only to someone who sees the KPI.
 */
export function LensTable({ lenses, kpis, signals, subs, widgetOf, focus, onEdit, onGone }: { lenses: readonly Lens[]; kpis: readonly Kpi[]; signals: readonly Signal[]; subs: readonly LensSubscription[]; widgetOf: (kpi: Id) => Widget | undefined; focus?: Id; onEdit: (l: Lens) => void; onGone?: () => void }) {
  const { sees } = usePersona();
  return (
    <div className="di-card di-tw">
      <table className="di-table">
        <caption className="di-sr">Lenses</caption>
        <thead>
          <tr>
            <th>Lens</th>
            <th>KPI and objective</th>
            <th>Kind</th>
            <th>Holds</th>
            <th>Owner</th>
            <th>Status</th>
            <th>
              <span className="di-sr">Actions</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {lenses.map((l) => {
            const k = kpis.find((x) => x.id === l.kpi);
            const v = lensVerdict(l);
            return (
              <tr key={l.id} id={`lens-${l.id}`} className={l.id === focus ? 'sel' : undefined}>
                <td>
                  <b className="di-strong">{l.name}</b>
                  <div className="di-small di-muted">{l.objective}</div>
                </td>
                <td>
                  {k?.label ?? l.kpi}
                  <div className="di-small di-muted">{k && sees(k) ? goalText(l.goal, k.unit) : 'Objective outside your data access'}</div>
                </td>
                <td>{kindLabel(l.kind)}</td>
                <td>
                  <Tag tone={VERDICT[v].tone}>{VERDICT[v].label}</Tag>
                </td>
                <td>{l.owner}</td>
                <td>
                  <Tag tone={STATUS[l.status].tone}>{STATUS[l.status].label}</Tag>
                </td>
                <td className="r">
                  <LensActionsBar lens={l} signals={signals} subs={subs} widget={widgetOf(l.kpi)} onEdit={onEdit} onGone={onGone} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
