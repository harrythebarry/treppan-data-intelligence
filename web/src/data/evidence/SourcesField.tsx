import type { Source } from '../../features/data/types';
import { Checkbox } from '../common/Field';
import { SOURCE_KINDS } from './labels';

/** "Where to look": the sources Evidence Intelligence can search, as checkboxes. Keeps a source's own label when it has one. */
export function SourcesField({ value, onChange, error, disableFigure }: { value: Source[]; onChange: (next: Source[]) => void; error?: string; disableFigure?: boolean }) {
  return (
    <fieldset className="di-fieldset" aria-invalid={error ? true : undefined}>
      <legend>Where to look</legend>
      <div className="di-ev-sources">
        {SOURCE_KINDS.map((s) => {
          const on = value.some((v) => v.kind === s.kind);
          return (
            <Checkbox
              key={s.kind}
              label={value.find((v) => v.kind === s.kind)?.label ?? s.label}
              checked={on}
              disabled={s.kind === 'figure' && disableFigure && !on}
              onChange={(e) => onChange(e.target.checked ? [...value, { kind: s.kind, label: s.label }] : value.filter((v) => v.kind !== s.kind))}
            />
          );
        })}
      </div>
      {error ? <span className="di-err di-small" role="alert">{error}</span> : null}
    </fieldset>
  );
}
