import * as React from "react";
import { usePortalContainer } from "../../lib/portal";
import { XIcon } from "lucide-react";
import { Dialog as DialogPrimitive } from "radix-ui";

/** A right-hand drawer on the dialog primitive: focus is trapped and Escape closes it. */
export function Sheet({
  open,
  onOpenChange,
  title,
  description,
  className = "",
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal container={usePortalContainer()}>
        <DialogPrimitive.Overlay className="sheet-overlay" />
        <DialogPrimitive.Content
          className={"sheet " + className}
          tabIndex={-1}
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            (event.currentTarget as HTMLElement | null)?.focus();
          }}
        >
          <DialogPrimitive.Title className="sr-only">{title}</DialogPrimitive.Title>
          <DialogPrimitive.Description className="sr-only">{description ?? title}</DialogPrimitive.Description>
          {children}
          <DialogPrimitive.Close className="sheet-close" aria-label="Close">
            <XIcon size={18} />
          </DialogPrimitive.Close>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
