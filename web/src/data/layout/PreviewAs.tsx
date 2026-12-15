import * as Popover from '@radix-ui/react-popover';
import { Check } from 'lucide-react';
import { useState, type ReactNode } from 'react';
import { usePortalRoot } from '../context';
import { usePersona } from '../persona/usePersona';

/**
 * "Preview as": draws the whole app as the CFO, the CEO, a Head of department or a Team member. Data administrators
 * and the CFO have it on a backend; everyone has it on the mocks. `trigger` is the avatar or the me-card.
 */
export function PreviewAs({ trigger, side = 'bottom', align = 'end' }: { trigger: ReactNode; side?: 'top' | 'bottom' | 'right'; align?: 'start' | 'end' }) {
  const root = usePortalRoot();
  const { persona, personas, setPersona, canPreview, me, access } = usePersona();
  const [open, setOpen] = useState(false);
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild aria-haspopup="menu">
        {trigger}
      </Popover.Trigger>
      <Popover.Portal container={root ?? undefined}>
        <Popover.Content className="di-menu" side={side} align={align} sideOffset={8} collisionPadding={12} style={{ width: 280 }}>
          <span className="di-mh">
            {me ? `${me.name} · ${access?.role.name ?? ''}` : 'Your account'}
          </span>
          {canPreview ? (
            <div role="menu" aria-label="Preview as">
              <hr />
              <span className="di-mh">Preview as</span>
              {personas.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  role="menuitemradio"
                  aria-checked={p.id === persona}
                  onClick={() => {
                    setPersona(p.id);
                    setOpen(false);
                  }}
                >
                  <b style={{ fontWeight: 500, display: 'flex', gap: 6, alignItems: 'center' }}>
                    {p.id === persona ? <Check size={14} aria-hidden="true" /> : null}
                    {p.name}
                  </b>
                  <span>{p.title}</span>
                </button>
              ))}
            </div>
          ) : null}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
