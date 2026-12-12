// Matches services/agora/modules/staffaudit/router.py (dead side-effect rows, Kimi H1). Admin only.
import { http } from "./http";

/** One kind of side effect that gave up after its retries. `replayable` false = a money kind: quarantined, reconciled by
 * hand (the replay route answers 409 for it). The list has counts only: no payloads, keys, errors or row ids. */
export interface DeadKind { kind: string; dead: number; oldest_at: string | null; replayable: boolean }
export interface DeadOutbox { total: number; kinds: DeadKind[] }

export const staffaudit = {
  deadOutbox: () => http.get<DeadOutbox>("/staffaudit/outbox/dead"),
  /** Needs a row id; the list route gives none yet, so the web shows counts only. */
  replay: (itemId: string) => http.post<unknown>(`/staffaudit/outbox/dead/${encodeURIComponent(itemId)}/replay`),
};
