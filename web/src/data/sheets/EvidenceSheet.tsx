import { Link } from 'react-router-dom';
import { AccessLock } from '../common/AccessLock';
import { Sheet } from '../common/Sheet';
import { Tag } from '../common/Tag';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { useDataResource } from '../useData';
import { aed, fmt } from '../widgets/format';
import type { SheetRequest } from './useSheets';

type Req = Extract<SheetRequest, { type: 'evidence' }>;

/** The evidence behind a figure: certification, load and owner, definition, transactions, and what is around it in Brain. */
export function EvidenceSheet({ request, onClose }: { request: Req; onClose: () => void }) {
  const repos = useRepos();
  const slice = request.slice ?? 'Group';
  const ev = useDataResource(`evidence:figure:${request.kpi}:${slice}`, () => repos.figures.figureEvidence(request.kpi, slice));
  const e = ev.data;
  const link = (kind: string, id: string) => (kind === 'room' ? dataPaths.room(id) : kind === 'case' ? dataPaths.evidenceCase(id) : dataPaths.tracked);
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()} title={e ? `Evidence · ${e.kpi.label}` : 'Evidence'}>
      {ev.error ? <AccessLock /> : null}
      {!e ? (
        ev.error ? null : <div className="di-skel" style={{ height: 200 }} aria-hidden="true" />
      ) : (
        <>
          <div className="di-row center tight">
            <Tag tone={e.kpi.cert === 'certified' ? 'green' : e.kpi.cert === 'work' ? 'blue' : 'amber'}>{e.kpi.cert === 'certified' ? 'Certified' : e.kpi.cert === 'work' ? 'Counted by Brain' : 'Under review'}</Tag>
            <span className="di-small di-muted">
              Load of {e.load.label} · owner {e.kpi.owner}
              {slice !== 'Group' ? ` · ${slice}` : ''}
            </span>
          </div>
          <div className="di-box pad">
            <h3>Definition</h3>
            <p className="di-small">{e.definition}</p>
            {e.figure ? (
              <p className="di-small">
                Value now <b className="di-num">{fmt(e.figure.value, e.kpi.unit)}</b>; previous load {fmt(e.figure.prev, e.kpi.unit)}
                {e.figure.target !== undefined ? `; target ${fmt(e.figure.target, e.kpi.unit)}` : ''}.
              </p>
            ) : (
              <AccessLock>the figure itself</AccessLock>
            )}
            {e.signedOffBy ? <p className="di-small di-muted">Signed off by {e.signedOffBy}.</p> : null}
          </div>
          <div className="di-box pad">
            <h3>Transactions</h3>
            {e.transactions.length ? (
              <div className="di-tw">
                <table className="di-table">
                  <caption className="di-sr">Source lines behind the figure</caption>
                  <tbody>
                    {e.transactions.map((t) => (
                      <tr key={t.ref}>
                        <td>{t.ref}</td>
                        <td>{t.where}</td>
                        <td className="r di-num">{aed(t.amount, true)}</td>
                        <td className="di-muted">{t.note}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <span className="di-small di-muted">On the data engine every figure drills to its source lines.</span>
            )}
          </div>
          <div className="di-box pad">
            <h3>Around it in Brain</h3>
            {e.around.length ? (
              e.around.map((a) => (
                <Link key={`${a.kind}-${a.id}`} to={link(a.kind, a.id)} onClick={onClose} className="di-small">
                  {a.kind === 'room' ? 'Room' : a.kind === 'case' ? 'Case' : a.kind === 'task' ? 'Task' : 'Meeting'}: {a.title}
                </Link>
              ))
            ) : (
              <span className="di-small di-muted">No rooms, cases or meetings mention it yet.</span>
            )}
            {e.hiddenCount ? <span className="di-small di-muted">{e.hiddenCount} more outside your access.</span> : null}
          </div>
        </>
      )}
    </Sheet>
  );
}
