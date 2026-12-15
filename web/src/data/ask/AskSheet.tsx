import { Sheet } from '../common/Sheet';
import type { SheetRequest } from '../sheets/useSheets';
import { AskPanel } from './AskPanel';

type Req = Extract<SheetRequest, { type: 'ask' }>;

/** Ask the data, over whatever page the person is on, with that page's context. */
export function AskSheet({ request, onClose }: { request: Req; onClose: () => void }) {
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()} title="Ask the data">
      <AskPanel question={request.question} context={request.context} now={request.now} />
    </Sheet>
  );
}
