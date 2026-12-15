import { Link } from 'react-router-dom';
import type { Board } from '../../features/data/types';
import { Button } from '../common/Button';
import { Tag } from '../common/Tag';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { usePeople } from '../useData';
import { canEditBoard, scopeName } from './boardRules';
import { useBoardActions } from './useBoards';

/** One board in the workspace: its name and description, status, owner, reach, size, followers and Follow. */
export function BoardRow({ board: b }: { board: Board }) {
  const { nameOf } = usePeople();
  const { me } = usePersona();
  const { toggleFollow } = useBoardActions();
  return (
    <tr>
      <td>
        <Link to={b.opens ?? dataPaths.board(b.id)}>{b.title}</Link>
        {b.isDefault ? <Tag tone="blue">Default</Tag> : null}
        {b.description ? <div className="di-small di-muted di-clamp">{b.description}</div> : null}
      </td>
      <td>
        {b.certified ? <Tag tone="green">Certified</Tag> : <Tag>Not certified</Tag>} {!b.standard && !canEditBoard(b, me?.id) ? <Tag tone="gray">{b.publishedFrom ? 'Your copy' : 'View only'}</Tag> : null} {b.behind ? <Tag tone="amber">Behind your board</Tag> : null}
      </td>
      <td>{b.standard ? 'Finance' : b.owner === me?.id ? 'You' : nameOf(b.owner)}</td>
      <td>{scopeName(b)}</td>
      <td className="r">{b.pages.length}</td>
      <td className="r">{b.followers}</td>
      <td className="r di-bfollow">
        <Button size="sm" on={b.following} aria-pressed={b.following} aria-label={`${b.following ? 'Following' : 'Follow'} ${b.title}`} onClick={() => void toggleFollow(b)}>
          {b.following ? 'Following' : 'Follow'}
        </Button>
      </td>
    </tr>
  );
}
