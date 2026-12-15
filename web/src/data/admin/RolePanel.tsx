import { useNavigate } from 'react-router-dom';
import type { Persona, Role } from '../../features/data/types';
import { Button } from '../common/Button';
import { Checkbox } from '../common/Field';
import { Tag } from '../common/Tag';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { usePeople } from '../useData';
import { CONTROL_NAME, controlShown, partShown, PARTS, PART_NAME, SCOPE_NAME, type Control, type Pending } from './access';

/** One role's parts (module rights) and finance controls; changes join the pending bar. Preview as the role, when a persona holds it. */
export function RolePanel({ role, pending, onPart, onControl, personas }: { role: Role; pending: Pending; onPart: (part: (typeof PARTS)[number], v: boolean) => void; onControl: (c: Control, v: boolean) => void; personas: Persona[] }) {
  const { nameOf } = usePeople();
  const { setPersona, canPreview } = usePersona();
  const navigate = useNavigate();
  const persona = personas.find((p) => p.role === role.id);
  return (
    <aside className="di-card pad di-stack di-ad-role" aria-label={`Role: ${role.name}`}>
      <div className="di-row center between">
        <h2>{role.name}</h2>
        <Tag>{SCOPE_NAME[role.scope]}</Tag>
      </div>
      <span className="di-small di-muted">Held by {role.people.length ? role.people.map(nameOf).join(', ') : 'nobody yet'}</span>
      <fieldset className="di-fieldset">
        <legend>Modules</legend>
        {PARTS.map((p) => (
          <Checkbox key={p} label={PART_NAME[p] + (pending.parts[role.id]?.[p] !== undefined ? ' (unsaved)' : '')} checked={partShown(pending, role, p)} onChange={(e) => onPart(p, e.target.checked)} />
        ))}
      </fieldset>
      <fieldset className="di-fieldset">
        <legend>Finance control</legend>
        {(Object.keys(CONTROL_NAME) as Control[]).map((c) => (
          <Checkbox key={c} label={CONTROL_NAME[c] + (pending.controls[role.id]?.[c] !== undefined ? ' (unsaved)' : '')} checked={controlShown(pending, role, c)} onChange={(e) => onControl(c, e.target.checked)} />
        ))}
      </fieldset>
      {persona && canPreview ? (
        <Button
          onClick={() => {
            setPersona(persona.id);
            navigate(dataPaths.home);
          }}
        >
          Preview as {role.name}
        </Button>
      ) : (
        <span className="di-note">No preview persona holds this role.</span>
      )}
    </aside>
  );
}
