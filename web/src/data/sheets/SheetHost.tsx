import { useCallback, useMemo, useState, type ReactNode } from 'react';
import { AddToDashboardSheet } from './AddToDashboard';
import { AlertSheet } from './AlertSheet';
import { AskSheet } from './AskSheet';
import { EvidenceSheet } from './EvidenceSheet';
import { LensSheet } from './LensSheet';
import { RaiseTaskSheet } from './RaiseTaskSheet';
import { SheetsContext, type SheetRequest, type SheetsApi } from './useSheets';
import { WatchSheet } from './WatchSheet';

/** Makes `useSheets()` available below it and draws the one open sheet. */
export function SheetHost({ children }: { children: ReactNode }) {
  const [req, setReq] = useState<(SheetRequest & { n: number }) | null>(null);
  const close = useCallback(() => setReq(null), []);
  const api = useMemo<SheetsApi>(() => ({ open: (r) => setReq((cur) => ({ ...r, n: (cur?.n ?? 0) + 1 })), close }), [close]);
  let sheet: ReactNode = null;
  if (req) {
    const key = `${req.type}-${req.n}`;
    switch (req.type) {
      case 'addToDashboard':
        sheet = <AddToDashboardSheet key={key} request={req} onClose={close} />;
        break;
      case 'alert':
        sheet = <AlertSheet key={key} request={req} onClose={close} />;
        break;
      case 'lens':
        sheet = <LensSheet key={key} request={req} onClose={close} />;
        break;
      case 'watch':
        sheet = <WatchSheet key={key} request={req} onClose={close} />;
        break;
      case 'evidence':
        sheet = <EvidenceSheet key={key} request={req} onClose={close} />;
        break;
      case 'raiseTask':
        sheet = <RaiseTaskSheet key={key} request={req} onClose={close} />;
        break;
      case 'ask':
        sheet = <AskSheet key={key} request={req} onClose={close} />;
        break;
    }
  }
  return (
    <SheetsContext.Provider value={api}>
      {children}
      {sheet}
    </SheetsContext.Provider>
  );
}
