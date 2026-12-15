import * as Dialog from '@radix-ui/react-dialog';
import { X } from 'lucide-react';
import type { ReactNode } from 'react';
import { usePortalRoot } from '../context';

/**
 * A side panel (Radix Dialog): focus is trapped inside, Escape closes, and focus returns to the opener.
 * It portals into the app root so it keeps the theme.
 */
export function Sheet({ open, onOpenChange, title, description, children, footer }: { open: boolean; onOpenChange: (open: boolean) => void; title: string; description?: string; children: ReactNode; footer?: ReactNode }) {
  const root = usePortalRoot();
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal container={root ?? undefined}>
        <Dialog.Overlay className="di-scrim" />
        <Dialog.Content className="di-sheet" {...(description ? {} : { 'aria-describedby': undefined })}>
          <header>
            <Dialog.Title asChild>
              <h2>{title}</h2>
            </Dialog.Title>
            <Dialog.Close className="di-iconbtn" aria-label="Close">
              <X size={18} aria-hidden="true" />
            </Dialog.Close>
          </header>
          <div className="di-sheet-b">
            {description ? <Dialog.Description className="di-muted">{description}</Dialog.Description> : null}
            {children}
          </div>
          {footer ? <footer>{footer}</footer> : null}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
