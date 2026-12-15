import type { Person } from '../../features/data/types';

/** A person's initials in a tone picked from their id (no colour values in components). */
export function Avatar({ person, id, size = 'sm' }: { person?: Person; id: string; size?: 'sm' | 'md' }) {
  const tone = [...id].reduce((a, c) => a + c.charCodeAt(0), 0) % 6;
  return (
    <span className={`di-pav ${size} t${tone}`} aria-hidden="true">
      {person?.initials ?? id.slice(0, 2).toUpperCase()}
    </span>
  );
}
