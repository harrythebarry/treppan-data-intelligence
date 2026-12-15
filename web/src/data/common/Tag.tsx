import type { ReactNode } from 'react';
import type { Tone } from '../../features/data/types';

/** A status pill. Status is always in words as well as colour. */
export function Tag({ tone = 'gray', children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return (
    <span className={`di-tag di-t-${tone}`} title={title}>
      {children}
    </span>
  );
}
