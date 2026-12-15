import { describeError, isDataError } from '../../features/data/errors';
import type { Filters } from '../../features/data/types';
import { AccessLock } from '../common/AccessLock';
import { Button } from '../common/Button';
import { DataUnavailable } from '../common/DataUnavailable';
import { Sheet } from '../common/Sheet';
import { useRepos } from '../context';
import { useSheets } from '../sheets/useSheets';
import { useDataResource } from '../useData';
import { aed } from '../widgets/format';

/** A table row drilled to its source lines: the ledger, the bank and the mail behind it. Cut to the person's access. */
export function DrillSheet({ widget, row, filters, onClose }: { widget: string; row: string; filters: Filters; onClose: () => void }) {
  const { boards } = useRepos();
  const sheets = useSheets();
  const drill = useDataResource(`boards:drill:${widget}:${row}:${JSON.stringify(filters)}`, () => boards.drill(widget, row, filters));
  const d = drill.data;
  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={d?.title ?? 'Transactions'}
      footer={
        d ? (
          <>
            <Button onClick={onClose}>Close</Button>
            <Button
              variant="primary"
              onClick={() => {
                onClose();
                sheets.open({ type: 'raiseTask', widget, slice: d.slice });
              }}
            >
              Raise task
            </Button>
          </>
        ) : (
          <Button onClick={onClose}>Close</Button>
        )
      }
    >
      {drill.error ? (
        isDataError(drill.error, 'out_of_scope') || isDataError(drill.error, 'forbidden') ? (
          <AccessLock>These lines are outside your data access.</AccessLock>
        ) : isDataError(drill.error, 'not_found') ? (
          <p className="di-muted">This row has no source lines to show.</p>
        ) : isDataError(drill.error, 'invalid') ? (
          <p className="di-muted">{describeError(drill.error)}</p>
        ) : (
          <DataUnavailable onRetry={() => void drill.reload()} />
        )
      ) : !d ? (
        <div className="di-skel" style={{ height: 120 }} aria-busy="true" />
      ) : (
        <>
          <p className="di-muted">{d.where}</p>
          <div className="di-box di-tw">
            <table className="di-table">
              <caption className="di-sr">Source lines for {d.title}</caption>
              <thead>
                <tr>
                  <th scope="col">Source</th>
                  <th scope="col">Line</th>
                  <th scope="col" className="r">
                    Amount
                  </th>
                </tr>
              </thead>
              <tbody>
                {d.lines.map((l, i) => (
                  <tr key={`${i}-${l.line}`}>
                    <td>{l.source}</td>
                    <td>{l.line}</td>
                    <td className="r">{l.amount !== undefined ? aed(l.amount, true) : <span className="di-muted">–</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {d.total !== undefined && d.total > d.lines.length ? <span className="di-note">The first {d.lines.length} of {d.total} records, largest first.</span> : null}
          <span className="di-note">Read from the load the board shows. Raise task opens a Brain task tracked to this figure and slice.</span>
        </>
      )}
    </Sheet>
  );
}
