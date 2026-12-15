import { useId, type ComponentProps, type ReactNode } from 'react';

type Common = { label: ReactNode; error?: string | null; hint?: ReactNode };

/** A labelled text input; `error` marks it invalid and says why. */
export function TextField({ label, error, hint, ...input }: Common & ComponentProps<'input'>) {
  const id = useId();
  return (
    <label className="di-field" data-invalid={error ? 'true' : undefined}>
      {label}
      <input aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-e` : undefined} {...input} />
      {error ? (
        <span className="di-err" id={`${id}-e`}>
          {error}
        </span>
      ) : hint ? (
        <span className="di-note">{hint}</span>
      ) : null}
    </label>
  );
}

export function TextArea({ label, error, hint, rows = 3, ...input }: Common & ComponentProps<'textarea'>) {
  const id = useId();
  return (
    <label className="di-field" data-invalid={error ? 'true' : undefined}>
      {label}
      <textarea rows={rows} aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-e` : undefined} {...input} />
      {error ? (
        <span className="di-err" id={`${id}-e`}>
          {error}
        </span>
      ) : hint ? (
        <span className="di-note">{hint}</span>
      ) : null}
    </label>
  );
}

export interface Option {
  value: string;
  label: string;
  disabled?: boolean;
}

export function SelectField({ label, options, error, hint, ...select }: Common & ComponentProps<'select'> & { options: Option[] }) {
  return (
    <label className="di-field" data-invalid={error ? 'true' : undefined}>
      {label}
      <select aria-invalid={error ? true : undefined} {...select}>
        {options.map((o) => (
          <option key={o.value} value={o.value} disabled={o.disabled}>
            {o.label}
          </option>
        ))}
      </select>
      {error ? <span className="di-err">{error}</span> : hint ? <span className="di-note">{hint}</span> : null}
    </label>
  );
}

export function Checkbox({ label, disabled, ...input }: { label: ReactNode } & Omit<ComponentProps<'input'>, 'type'>) {
  return (
    <label className={`di-check${disabled ? ' dis' : ''}`}>
      <input type="checkbox" disabled={disabled} {...input} />
      {label}
    </label>
  );
}
