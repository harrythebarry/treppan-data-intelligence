import { X } from 'lucide-react';
import { Button } from '../common/Button';
import { SelectField } from '../common/Field';
import { slicersFromParams, withSlicer } from './boardRules';
import { useDimensions } from './useBoards';

/** Period, company, project and "compare with", in the address; and the selection made on a chart, which can be cleared. */
export function Slicers({ params, cross, onChange, onClearCross }: { params: URLSearchParams; cross: string | null; onChange: (next: URLSearchParams) => void; onClearCross: () => void }) {
  const dims = useDimensions();
  const f = slicersFromParams(params);
  const d = dims.data;
  const projects = (d?.projects ?? []).filter((p) => !f.company || p.company === f.company);
  const set = (key: 'period' | 'company' | 'project' | 'compare', value: string) => onChange(withSlicer(params, key, value, d?.projects ?? []));
  return (
    <div className="di-slicers" role="group" aria-label="Slicers">
      <SelectField label="Period" value={f.period ?? d?.periods[0]?.id ?? ''} disabled={!d} options={(d?.periods ?? []).map((p) => ({ value: p.id, label: p.label }))} onChange={(e) => set('period', e.target.value === d?.periods[0]?.id ? '' : e.target.value)} />
      <SelectField label="Company" value={f.company ?? ''} disabled={!d} options={[{ value: '', label: 'All companies' }, ...(d?.companies ?? []).map((c) => ({ value: c, label: c }))]} onChange={(e) => set('company', e.target.value)} />
      <SelectField label="Project" value={f.project ?? ''} disabled={!d} options={[{ value: '', label: 'All projects' }, ...projects.map((p) => ({ value: p.name, label: p.name }))]} onChange={(e) => set('project', e.target.value)} />
      <SelectField
        label="Compare with"
        value={f.compare ?? ''}
        options={[
          { value: '', label: 'Nothing' },
          { value: 'last_year', label: 'Same month last year' },
        ]}
        onChange={(e) => set('compare', e.target.value)}
      />
      {cross ? (
        <Button size="sm" on icon={<X size={13} aria-hidden="true" />} onClick={onClearCross} aria-label={`Clear the selection ${cross}`} className="di-self-end">
          Selected: {cross}
        </Button>
      ) : null}
    </div>
  );
}
