import * as Popover from '@radix-ui/react-popover';
import { useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { usePortalRoot } from '../context';

export interface MenuItem {
  id: string;
  label: string;
  /** A second line saying what it does, or why it is disabled. */
  hint?: string;
  onSelect?: () => void;
  disabled?: boolean;
  danger?: boolean;
  /** Draws a rule above, with an optional heading ("On this board"). */
  section?: string | true;
}

/**
 * A keyboard-first menu on a Radix popover: arrow keys move, Enter or Space chooses, Escape closes and focus returns to
 * the trigger. `trigger` is the button (it receives aria-haspopup and the open state).
 */
export function Menu({ trigger, items, label, align = 'end', width }: { trigger: ReactNode; items: MenuItem[]; label: string; align?: 'start' | 'end'; width?: number }) {
  const root = usePortalRoot();
  const [open, setOpen] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  const focusable = () => [...(list.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [])];
  const move = (e: KeyboardEvent) => {
    const els = focusable();
    const i = els.indexOf(document.activeElement as HTMLElement);
    const d = e.key === 'ArrowDown' ? 1 : e.key === 'ArrowUp' ? -1 : 0;
    if (e.key === 'Home' || e.key === 'End') {
      e.preventDefault();
      els[e.key === 'Home' ? 0 : els.length - 1]?.focus();
    } else if (d) {
      e.preventDefault();
      els[(i + d + els.length) % els.length]?.focus();
    }
  };
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild aria-haspopup="menu">
        {trigger}
      </Popover.Trigger>
      <Popover.Portal container={root ?? undefined}>
        <Popover.Content
          className="di-menu"
          align={align}
          sideOffset={6}
          collisionPadding={12}
          style={width ? { width } : undefined}
          onOpenAutoFocus={(e) => {
            e.preventDefault();
            focusable()[0]?.focus();
          }}
        >
          <div role="menu" aria-label={label} ref={list} onKeyDown={move}>
            {items.map((it) => (
              <div key={it.id} style={{ display: 'contents' }}>
                {it.section ? (
                  <>
                    <hr />
                    {typeof it.section === 'string' ? <span className="di-mh">{it.section}</span> : null}
                  </>
                ) : null}
                <button
                  type="button"
                  role="menuitem"
                  className={it.danger ? 'del' : undefined}
                  aria-disabled={it.disabled || undefined}
                  onClick={() => {
                    if (it.disabled) return;
                    setOpen(false);
                    it.onSelect?.();
                  }}
                >
                  {it.label}
                  {it.hint ? <span>{it.hint}</span> : null}
                </button>
              </div>
            ))}
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
