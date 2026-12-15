import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { isDataPath } from '../paths';
import { insidePath } from './insidePath';

/** A record's title, opening where it is in Brain or in this app. A link that leads anywhere else is plain text. */
export function InsideLink({ link, children, onClick }: { link?: string | null; children: ReactNode; onClick?: () => void }) {
  const to = insidePath(link);
  if (!to) return <span>{children}</span>;
  if (isDataPath(to))
    return (
      <Link to={to} onClick={onClick}>
        {children}
      </Link>
    );
  return (
    <a href={to} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  );
}
