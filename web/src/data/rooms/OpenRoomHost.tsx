import { useSearchParams } from 'react-router-dom';
import { OpenRoomSheet } from './OpenRoomSheet';
import { OPEN_PARAMS, openStartOf } from './rules';

/**
 * Draws "Open a Dataroom" when the address asks for it (`?open=figure|signal|case|blank`, see `openRoomPath`), so any
 * page or module can link to it. Closing takes the request out of the address.
 */
export function OpenRoomHost() {
  const [params, setParams] = useSearchParams();
  const start = openStartOf(params);
  if (!start) return null;
  const close = () =>
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        OPEN_PARAMS.forEach((k) => n.delete(k));
        return n;
      },
      { replace: true },
    );
  return <OpenRoomSheet key={params.toString()} start={start} onClose={close} />;
}
