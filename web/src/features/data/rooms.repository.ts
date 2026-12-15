import type { EvidenceRef, FilingOptions, Id, Message, MessageCreate, Room, RoomCreate, RoomOutcome, RoomPatch, RoomTask, RoomView, SoftDeleted } from './types';

/**
 * Datarooms: rooms, members, messages and decisions.
 * Routes: architecture section 5.2, "Datarooms".
 *
 * - Opening a room needs "Datarooms: open"; its title names people and directions, never a figure (`figure_in_title`).
 * - Inviting someone whose access does not cover the room's scope throws `out_of_scope`.
 * - Deleting a room with a proposed decision throws `has_decision`; a closed room, or one with a recorded decision (even
 *   reopened, even superseded), is a record and throws `is_record`. Reopening never takes a decision off the record.
 * - A closed room is a record: its messages are neither posted, edited nor deleted (`is_record`).
 * - A deleted message keeps its place in the thread (`deletedAt` set, text gone).
 * - A message stating a figure without evidence is `held` (its text shown only to its author) until evidence is
 *   attached or its claim is checked.
 * - Figures in messages (`data`, answer cards) are cut to the reader's access. So is any figure written in text (a
 *   message, the description, a decision, a disagreement's reason, an evidence label) for a reader who does not see the
 *   room's figure: the text is left out and `textHidden` / `descriptionHidden` / `reasonHidden` is set (the author
 *   always reads their own words).
 * - Messages are answered in time order. "My department's" rooms the reader is not in come as a summary (no members,
 *   description or decision; `memberCount`).
 * - Members other than the actor are told (`RoomNotice`, the daily bundle) of new messages as a digest, a proposed
 *   decision, closing, reopening, and their own invite. `unread` is the reader's own count; `markRead` clears it.
 */
export interface RoomsRepository {
  /** Without a view: every room I am a member of, in any state. */
  list(view?: RoomView): Promise<Room[]>;
  get(id: Id): Promise<Room>;
  create(input: RoomCreate): Promise<Room>;
  update(id: Id, patch: RoomPatch, version: number): Promise<Room>;
  remove(id: Id, version: number): Promise<SoftDeleted>;
  restore(id: Id): Promise<Room>;
  /** Departments and projects a room can be filed under. */
  filingOptions(): Promise<FilingOptions>;
  /** The reader has read the room: clears their unread count and their notices about it. */
  markRead(id: Id): Promise<void>;

  addMember(roomId: Id, person: Id): Promise<Room>;
  removeMember(roomId: Id, person: Id): Promise<Room>;
  /** Undoes a removal: the member comes back with the role and place they had (owner; `not_found` if never removed). */
  restoreMember(roomId: Id, person: Id): Promise<Room>;
  handover(roomId: Id, to: Id, version: number): Promise<Room>;

  messages(roomId: Id): Promise<Message[]>;
  post(roomId: Id, message: MessageCreate): Promise<Message>;
  editMessage(roomId: Id, messageId: Id, text: string): Promise<Message>;
  deleteMessage(roomId: Id, messageId: Id): Promise<SoftDeleted>;
  restoreMessage(roomId: Id, messageId: Id): Promise<Message>;
  /** The author attaches evidence to their message; a held message is released. Needs evidence (`needs_evidence`). */
  attachEvidence(roomId: Id, messageId: Id, evidence: EvidenceRef[]): Promise<Message>;
  /**
   * Its author (only: `not_owner`) sends the message's statement to Evidence as a claim check; a held message is
   * released and links the case. The case's reviewer is someone who sees the room's figure (the owner when they do).
   * Editing the message's figures afterwards drops the link and holds it again.
   */
  checkClaim(roomId: Id, messageId: Id): Promise<Message>;

  /** Needs evidence (`needs_evidence`). */
  proposeDecision(roomId: Id, text: string, evidence: EvidenceRef[]): Promise<Room>;
  agree(roomId: Id): Promise<Room>;
  /** Needs a reason (`needs_reason`). */
  disagree(roomId: Id, reason: string): Promise<Room>;
  /** Soft: the decision is set aside with its agreements and disagreements; a recorded one refuses (`is_record`). */
  withdraw(roomId: Id): Promise<Room>;
  /** Undoes a withdrawal (its proposer), unless another decision was proposed since (`has_decision`). */
  restoreDecision(roomId: Id): Promise<Room>;
  /** Closes and, in the same write, files the room (`filedUnder`, when given). */
  close(roomId: Id, outcome: RoomOutcome, version: number, filedUnder?: Room['filedUnder']): Promise<Room>;
  /** Within 30 days of closing. A recorded decision stays recorded. */
  reopen(roomId: Id, version: number): Promise<Room>;
  archive(roomId: Id, version: number): Promise<Room>;

  /** Tasks raised from the room, with their state (no figures). */
  tasks(roomId: Id): Promise<RoomTask[]>;
}
