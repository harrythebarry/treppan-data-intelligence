/** What every part of a room page reads: the room, its thread, its KPI and widget, and who is reading. */
import { createContext, useContext } from 'react';
import type { EvidenceRef, Kpi, Message, Room, Widget } from '../../features/data/types';

export interface RoomValue {
  room: Room;
  messages: Message[];
  kpi?: Kpi;
  /** The KPI tile that draws the room's figure (for the widget menu, Raise task and Add data). */
  widget?: Widget;
  /** The widgets were read, so a missing `widget` means there is none. */
  widgetsLoaded: boolean;
  /** KPI names, for telling a name ("Payables due in 30 days") from a figure in a title. */
  kpiLabels: string[];
  me?: string;
  isOwner: boolean;
  ownerName: string;
  /** The room is open (not closed or archived). */
  open: boolean;
  /** Evidence the room offers to attach. */
  choices: EvidenceRef[];
  /** Reads the room again (after a version conflict). */
  reload(): void;
}

export const RoomContext = createContext<RoomValue | null>(null);

export function useRoom(): RoomValue {
  const v = useContext(RoomContext);
  if (!v) throw new Error('useRoom outside a room page.');
  return v;
}
