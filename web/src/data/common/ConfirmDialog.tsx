import * as Dialog from '@radix-ui/react-dialog';
import { useCallback, useRef, useState, type ReactNode } from 'react';
import { usePortalRoot } from '../context';
import { Button } from './Button';
import { ConfirmContext, type ConfirmOptions } from './confirm';

/**
 * Asks before a destructive action and names what will be lost. Cancel has the focus first; Escape cancels.
 * Use it directly (`open`), or through `useConfirm()` under `<ConfirmProvider>`.
 */
export function ConfirmDialog({ open, title, body, lost, confirmLabel, danger = true, onConfirm, onCancel }: ConfirmOptions & { open: boolean; onConfirm: () => void; onCancel: () => void }) {
  const root = usePortalRoot();
  const cancel = useRef<HTMLButtonElement>(null);
  return (
    <Dialog.Root open={open} onOpenChange={(o) => (o ? undefined : onCancel())}>
      <Dialog.Portal container={root ?? undefined}>
        <Dialog.Overlay className="di-scrim over" />
        <Dialog.Content
          className="di-dialog"
          role="alertdialog"
          onOpenAutoFocus={(e) => {
            e.preventDefault();
            cancel.current?.focus();
          }}
        >
          <Dialog.Title asChild>
            <h2>{title}</h2>
          </Dialog.Title>
          <Dialog.Description className="di-muted">{body}</Dialog.Description>
          {lost?.length ? (
            <ul className="di-small" aria-label="What will be lost" style={{ paddingInlineStart: 18 }}>
              {lost.map((l) => (
                <li key={l}>{l}</li>
              ))}
            </ul>
          ) : null}
          <div className="di-row end tight">
            <Button ref={cancel} onClick={onCancel}>
              Cancel
            </Button>
            <Button variant={danger ? 'danger-solid' : 'primary'} onClick={onConfirm}>
              {confirmLabel}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/** Makes `useConfirm()` available below it: one dialog at a time. */
export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [ask, setAsk] = useState<(ConfirmOptions & { resolve: (ok: boolean) => void }) | null>(null);
  const confirm = useCallback((opts: ConfirmOptions) => new Promise<boolean>((resolve) => setAsk({ ...opts, resolve })), []);
  const close = (ok: boolean) => {
    ask?.resolve(ok);
    setAsk(null);
  };
  return (
    <ConfirmContext.Provider value={confirm}>
      {children}
      {ask ? <ConfirmDialog open {...ask} onConfirm={() => close(true)} onCancel={() => close(false)} /> : null}
    </ConfirmContext.Provider>
  );
}
