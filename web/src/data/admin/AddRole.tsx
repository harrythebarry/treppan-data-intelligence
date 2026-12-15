import { useState } from 'react';
import type { RoleScope } from '../../features/data/types';
import { SelectField, TextField } from '../common/Field';
import { useRepos } from '../context';
import { useDataResource } from '../useData';
import { SCOPE_NAME } from './access';
import { ReasonAction } from './ReasonAction';

/** Add a role from a preset: its Brain role id, a name, how far it may reach, and why. It starts with the preset's levels. */
export function AddRole({ onAdded }: { onAdded: () => void }) {
  const { access } = useRepos();
  const presets = useDataResource('access:presets', () => access.presets());
  const [id, setId] = useState('');
  const [name, setName] = useState('');
  const [preset, setPreset] = useState('');
  const [scope, setScope] = useState<'' | RoleScope>('');
  const list = presets.data ?? [];
  const chosen = list.find((p) => p.id === (preset || list[0]?.id));
  return (
    <details className="di-card pad di-ad-newrole">
      <summary>
        <b>Add a role</b>
      </summary>
      <p className="di-small di-muted">The id is the role’s id in Brain. The new role starts with the levels of the preset and can be changed above, with a reason.</p>
      <ReasonAction
        label="Add role"
        done={`${name.trim()} added`}
        disabled={!chosen}
        run={(reason) => access.createRole({ id: id.trim(), name: name.trim(), preset: chosen?.id ?? '', ...(scope ? { scope } : {}) }, reason)}
        onDone={() => {
          setId('');
          setName('');
          onAdded();
        }}
      >
        <div className="di-grid di-g-3" style={{ width: '100%' }}>
          <TextField label="Brain role id" value={id} placeholder="regional_controller" onChange={(e) => setId(e.target.value)} />
          <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} />
          <SelectField label="Start from" value={chosen?.id ?? ''} onChange={(e) => setPreset(e.target.value)} options={list.map((p) => ({ value: p.id, label: p.name }))} />
          <SelectField
            label="Reach"
            value={scope}
            onChange={(e) => setScope(e.target.value as '' | RoleScope)}
            options={[{ value: '', label: chosen ? `As the preset: ${SCOPE_NAME[chosen.scope]}` : 'As the preset' }, ...(Object.keys(SCOPE_NAME) as RoleScope[]).map((s) => ({ value: s, label: SCOPE_NAME[s] }))]}
          />
        </div>
      </ReasonAction>
    </details>
  );
}
