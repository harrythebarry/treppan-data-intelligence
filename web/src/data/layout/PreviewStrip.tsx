import { Button } from '../common/Button';
import { usePersona } from '../persona/usePersona';

/**
 * Says the app is drawn as another role, and leads back. The server never opens more in a preview than its viewer may
 * open themselves: when that leaves something out, the strip says so.
 */
export function PreviewStrip() {
  const { access, endPreview } = usePersona();
  if (!access?.previewing) return null;
  return (
    <aside className="di-preview" aria-label="Preview">
      <span>
        <b>You are previewing as {access.role.name}.</b>
        {access.previewCut ? ' Figures outside your own access are left out of this preview.' : null}
      </span>
      <Button size="sm" onClick={endPreview}>
        End preview
      </Button>
    </aside>
  );
}
