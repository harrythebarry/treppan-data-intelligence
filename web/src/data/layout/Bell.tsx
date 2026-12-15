import * as Popover from '@radix-ui/react-popover';
import { Bell as BellIcon } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Tag } from '../common/Tag';
import { useRepos, usePortalRoot } from '../context';
import { useDataResource } from '../useData';

/** The bell: today's data items (at most five), each opening its page. */
export function Bell() {
  const repos = useRepos();
  const root = usePortalRoot();
  const [open, setOpen] = useState(false);
  const daily = useDataResource('home:daily', () => repos.home.daily());
  const n = daily.data?.length ?? 0;
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button type="button" className="di-iconbtn" aria-label={n ? `Notifications, ${n} today` : 'Notifications'}>
          <BellIcon size={17} aria-hidden="true" />
          {n ? <span className="di-dot" aria-hidden="true" /> : null}
        </button>
      </Popover.Trigger>
      <Popover.Portal container={root ?? undefined}>
        <Popover.Content className="di-menu" align="end" sideOffset={8} collisionPadding={12} style={{ width: 340 }}>
          <span className="di-mh">From the data today · at most 5 a day</span>
          {n ? (
            daily.data?.map((d) => (
              <Link key={d.id} to={d.to} className="di-li" style={{ padding: '8px 10px', borderRadius: 8 }} onClick={() => setOpen(false)}>
                <Tag tone={d.tone}>{d.kind}</Tag>
                <span className="di-grow di-small">{d.text}</span>
              </Link>
            ))
          ) : (
            <span className="di-mh">Nothing new today.</span>
          )}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
